-- Visual companion to the existing revenge timer. The server only sends
-- remaining tenths; peers follow their own displayed animation frames.
local atlas = require "wili_revenge_atlas"
local control = require "wili_revenge_control"
local M = { builds = atlas.builds }
local DUR = 13
-- Ignition leads into idle frame zero at the same 20 Hz.
local IGNITE_FRAMES, HZ = 16, 20
local IGNITE_TIME = IGNITE_FRAMES / HZ
local phase_index = {
    new = 0, waxing_quarter = 1, waxing_half = 2, waxing_threequarter = 3,
    full = 4, waning_threequarter = 5, waning_half = 6, waning_quarter = 7,
}
local light = { [0] = .15, .18, .34, .42, .47, .41, .26, .17 }
local function moon()
    local state, cave = TheWorld.state, TheWorld:HasTag("cave")
    local phase = state[cave and "cavemoonphase" or "moonphase"] or "new"
    if phase ~= "new" and phase ~= "full" then
        local waxing = state[cave and "iscavewaxingmoon" or "iswaxingmoon"]
        phase = (waxing and "waxing_" or "waning_") .. phase
    end
    return phase_index[phase] or 0
end

local prefix = "wili_scimitar_"
local gaits = { run = {}, walk = {} }
table.insert(gaits.run, { "wili_weapon_run_loop", "wili_weapon_run_pre", "wili_weapon_run_pst" })
for kind, names in pairs(gaits) do
    for _, base in ipairs({ prefix, "wili_carry_", "" }) do
        local p = base .. kind
        table.insert(names, { p .. "_loop", p .. "_pre", p .. "_pst" })
    end
    -- Hat-adjusted clips share the same motion and timing as their originals.
    for j = 1, #names do
        local n = names[j]
        if n[1] ~= kind .. "_loop" then
            for _, suffix in ipairs({ "_ct", "_sp", "_fa", "_ba", "_fb", "_bb", "_gf" }) do
                table.insert(names, { n[1] .. suffix, n[2] .. suffix, n[3] .. suffix })
            end
        end
    end
end
local idle_names = {}
for _, base in ipairs({ "idle_loop", "wili_carry_idle_loop", prefix .. "idle_loop" }) do
    for _, suffix in ipairs({ "", "_ct", "_sp", "_fa", "_ba", "_fb", "_bb", "_gf" }) do
        table.insert(idle_names, base .. suffix)
    end
end
local function in_idle(anim)
    for _, name in ipairs(idle_names) do
        if anim:IsCurrentAnimation(name) then return true end
    end
    return false
end
local function gait(anim, kind)
    for _, names in ipairs(gaits[kind]) do
        if anim:IsCurrentAnimation(names[1]) then return 1 end
        local pre = anim:IsCurrentAnimation(names[2])
        if pre or anim:IsCurrentAnimation(names[3]) then
            local duration = anim.GetCurrentAnimationLength and anim:GetCurrentAnimationLength() or 0
            local time = anim.GetCurrentAnimationTime and anim:GetCurrentAnimationTime() or 0
            local u = duration > 0 and math.min(1, time/duration) or 1
            return pre and u or 1-u, not pre
        end
    end
    return 0
end

-- Third result permits a local turn into the wind. It follows motion even
-- when the first run_pre frame looks idle or run_pst still looks like a run.
local function pose(anim, state, t, history_only)
    -- Only a stop or its queued idle can inherit wind from the last run.
    -- All other clips, including attack and burn-out, interrupt it immediately.
    local settle = state.settle
    state.settle = nil
    local frame = math.max(0, anim:GetCurrentAnimationFrame() or 0)
    local chain = anim:IsCurrentAnimation(prefix .. "chain_link_atk_pre")
        or anim:IsCurrentAnimation(prefix .. "chain_atk_pre")
    local stab = anim:IsCurrentAnimation(prefix .. "guard_atk")
    if chain then state.linked = true
    elseif not stab or frame > 1 then state.linked = nil end
    if t < IGNITE_TIME then
        if history_only then return end
        local i = math.min(IGNITE_FRAMES-1, math.floor(t*HZ))
        -- The last three ignition cels normally straighten into idle. Build
        -- wind instead, using the first settling group from gentle to strong.
        -- Re-evaluate the gait each tick so stopping mid-ignition still works.
        if i >= IGNITE_FRAMES-3 then
            local speed = gait(anim, "run")
            if speed >= .75 then return "settle", IGNITE_FRAMES-1-i end
        end
        return "in", i
    end
    if t >= DUR-1.2 then return "out", math.min(15, math.floor((t-DUR+1.2)*16/1.2)) end
    if stab then
        if state.linked and frame < 2 then return "next", frame end
        return "stab", math.min(19, frame+4)
    elseif anim:IsCurrentAnimation(prefix .. "guard_atk_pre") then
        return "stab", math.min(3, frame)
    elseif frame < 2 and anim:IsCurrentAnimation(prefix .. "spin_link_atk_pre") then
        return "link", frame
    end
    -- A shared cycle keeps the fuel in phase when switching movement speeds.
    local tick = math.floor((t-IGNITE_TIME)*HZ)
    local i = tick % 24
    local speed, stopping = gait(anim, "run")
    if settle and (stopping or in_idle(anim)) then
        -- Each group of three consecutive cels relaxes the wind. Use the
        -- absolute tick for the deadline so wrapping from 23 to 0 is safe.
        if tick >= settle+3 then
            -- Keep a long recovery from borrowing a walk cel at its end.
            if stopping then state.settle = settle end
            return "idle", i
        end
        state.settle = settle
        return tick < settle and "run" or "settle", i
    end
    if speed >= .75 then
        state.settle = tick - tick%3 + 3
        return "run", i, not stopping
    end
    if history_only then return end
    local walk, walk_stop = gait(anim, "walk")
    if speed > .23 or walk > .35 then return "walk", math.floor(i/2), not stopping and not walk_stop end
    return "idle", i, stopping == false or walk_stop == false
end

-- A dedicated server needs the previous run/attack even if nobody blinked
-- during it. Keep only that history; leave moon, atlas and rendering to peers.
local function track_history(inst)
    local s = inst._wili_revenge_fx
    if not s.started then return end
    local t = GetTime() - s.started
    if t < DUR-1.2 then pose(inst.AnimState, s, t, true) end
end

-- A blink is rendered later, possibly after the owner has changed pose or
-- the effect has ended. Send one immutable cel, never a second revenge timer.
local clips = { "in", "idle", "run", "walk", "settle", "stab", "link", "next", "out" }
local clip_id = {}
for id, name in ipairs(clips) do clip_id[name] = id - 1 end
local function head_id(m, clip, i)
    -- 32 slots per clip (currently at most 24 frames). Zero is the normal head.
    return 1 + (m * #clips + clip_id[clip]) * 32 + i
end

function M.snapshot(inst)
    local s = inst and inst._wili_revenge_fx
    if not s or not s.started then return 0 end
    local t = math.max(0, GetTime() - s.started)
    if t >= DUR or inst:HasTag("playerghost") or inst:HasTag("dead") then return 0 end
    if s.render then return s.head or 0 end
    -- Dedicated servers never install the display updater. Sample the same
    -- attack and clock without advancing the owner's pose bookkeeping.
    local clip, i = pose(inst.AnimState, { linked = s.linked, settle = s.settle }, t)
    return head_id(moon(), clip, i)
end

local function hide_face(a)
    a:OverrideSymbol("face", atlas.blank, "wr_hidden")
    a:OverrideSymbol("cheeks", atlas.blank, "wr_hidden")
end

local function put_head(a, m, clip, i, symbol, setlight)
    local build = atlas.builds[atlas.pages[m][clip][i+1]]
    a:OverrideSymbol("headbase", build, symbol)
    a:OverrideSymbol("headbase_hat", build, symbol)
    if setlight then
        a:SetSymbolLightOverride("headbase", light[m])
        a:SetSymbolLightOverride("headbase_hat", light[m])
    end
end

function M.apply_snapshot(a, id)
    if not id or id == 0 then return false end
    local key, i = math.floor((id-1)/32), (id-1)%32
    local m, clip = math.floor(key/#clips), clips[key%#clips + 1]
    if not (atlas.pages[m] and atlas.pages[m][clip][i+1]) then return false end
    hide_face(a)
    put_head(a, m, clip, i, string.format("wr%d_%s_%02d", m, clip, i), true)
    return true
end

local function clear(inst, state)
    if state.post then
        local loop = inst.components.updatelooper
        if loop then loop:RemovePostUpdateFn(state.post) end
        state.post = nil
    end
    state.since, state.symbol, state.phase, state.linked = nil, nil, nil, nil
    state.settle, state.head = nil, nil
    state.facing, state.turn = nil, nil
    if not inst._wili_flame_active then return end
    inst._wili_flame_active = nil
    local a = inst.AnimState
    for _, k in ipairs({"headbase", "headbase_hat"}) do
        a:ClearOverrideSymbol(k)
        a:SetSymbolLightOverride(k, 0)
    end
    a:ClearOverrideSymbol("cheeks")
    if inst._wili_eye_sym and not inst:HasTag("playerghost") then
        a:OverrideSymbol("face", "wili_eye_anim", inst._wili_eye_sym)
    else
        a:ClearOverrideSymbol("face")
    end
end

-- Facing is relative to each viewer's camera. Only a moving flame needs
-- to pick up wind after turning from a front view to either profile.
local function turn_wind(anim, state, t, clip, i, moving)
    if not anim.GetCurrentFacing then return clip, i end
    local previous = state.facing
    local facing = anim:GetCurrentFacing()
    state.facing = facing
    if not moving or facing == FACING_UP then
        state.turn = nil
        return clip, i
    end
    -- A momentary return to the front must not restart the same gust.
    if state.turn and t - state.turn >= 3/HZ - 1e-6 then state.turn = nil end
    local side = facing == FACING_LEFT or facing == FACING_RIGHT
    if side and (state.turn or previous == FACING_DOWN) then
        state.turn = state.turn or t
        -- Each three-cel group ends with the gentlest wind. Pick the group
        -- closest to the upcoming cycle phase, including the 23 -> 0 wrap.
        local tick = math.floor((state.turn - IGNITE_TIME)*HZ + 1e-6)
        local group = (math.floor((tick+4)/3)*3)%24
        local step = math.floor((t-state.turn)*HZ + 1e-6)
        return "settle", group+2-step
    end
    return clip, i
end

local function update(inst)
    local s = inst._wili_revenge_fx
    if not s.since then return end
    local t = math.max(0, GetTime() - s.since)
    if t >= DUR or inst:HasTag("playerghost") or inst:HasTag("dead") then
        clear(inst, s)
        return
    end
    local a, m = inst.AnimState, moon()
    local clip, i, moving = pose(a, s, t)
    -- A shared blink must not broadcast the host's camera turn to other players.
    s.head = head_id(m, clip, i)
    clip, i = turn_wind(a, s, t, clip, i, moving)
    local symbol = string.format("wr%d_%s_%02d", m, clip, i)
    if s.symbol == symbol then return end
    if not inst._wili_flame_active then
        inst._wili_flame_active = true
        hide_face(a)
    end
    put_head(a, m, clip, i, symbol, s.phase ~= m)
    s.phase, s.symbol = m, symbol
end

local function sync(inst)
    local s = inst._wili_revenge_fx
    if not s.render then return end
    local left = s.remaining:value()
    -- Two activations may share a replication interval, coalescing the zero.
    if s.post and s.last and left > s.last then clear(inst, s) end
    s.last = left
    if left == 0 or inst:HasTag("playerghost") then
        clear(inst, s)
    elseif not s.post then
        -- A player joining mid-proc receives the latest remaining time.
        -- Existing clients never restart ignition at a clock update.
        s.since = GetTime() - DUR + left/10
        if not inst.components.updatelooper then inst:AddComponent("updatelooper") end
        s.post = update
        inst.components.updatelooper:AddPostUpdateFn(update)
        update(inst)
    end
end

function M.install(inst)
    local s = {
        remaining = net_byte(inst.GUID, "wili.revengeleft", "wilirevengeleftdirty"),
        render = not TheNet:IsDedicated(),
    }
    inst._wili_revenge_fx = s
    if s.render then
        if not TheWorld.ismastersim then
            inst:ListenForEvent("wilirevengeleftdirty", sync)
            inst:DoTaskInTime(0, sync)
        end
        local function reset() clear(inst, s) end
        inst:ListenForEvent("death", reset)
        inst:ListenForEvent("ms_becameghost", reset)
    end
end

function M.stop(inst)
    control.stop(inst)
    local s = inst._wili_revenge_fx
    if not s then return end
    s.started = nil
    if s.clock then s.clock:Cancel(); s.clock = nil end
    if not s.render then clear(inst, s) end
    if inst:IsValid() then
        if s.remaining:value() ~= 0 then s.remaining:set(0) end
        if s.render then clear(inst, s) end
    end
end

function M.start(inst)
    local s = inst._wili_revenge_fx
    if not s or s.clock then return end
    local started = GetTime()
    s.started = started
    s.remaining:set(DUR*10)
    if s.render then
        sync(inst)
    else
        if not inst.components.updatelooper then inst:AddComponent("updatelooper") end
        s.post = track_history
        inst.components.updatelooper:AddPostUpdateFn(s.post)
        track_history(inst)
    end
    s.clock = inst:DoPeriodicTask(.5, function(player)
        local left = DUR - (GetTime() - started)
        if not player._wili_revenge_task or left <= 0 or
                not player.components.health or not player.components.health:IsInvincible() then
            M.stop(player)
        else
            s.remaining:set(math.max(1, math.floor(left*10+.5)))
        end
    end)
    control.start(inst)
end
return M
