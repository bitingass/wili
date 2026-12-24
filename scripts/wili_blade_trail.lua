-- Client-local overlays for the two Wili scimitars. The replicated edge
-- followers already identify the weapon, including on remote players.
local BANK = "wili_blade_trail"
local LENGTH = 7
local LIFETIME = LENGTH * FRAMES
local WALK = { "walk_loop", "walk_pre", "walk_pst" }
local RUN = { "run_loop", "run_pre", "run_pst" }
local FITTED = hash("wili_body_fit")
local STREAM = "wili_run_stream"

local function NewOverlay(owner, offset, bank)
    local fx = CreateEntity()
    fx.entity:AddTransform()
    fx.entity:AddAnimState()
    fx.entity:SetCanSleep(false)
    fx:AddTag("FX")
    fx:AddTag("NOCLICK")
    fx.persists = false
    fx.Transform:SetFourFaced()
    fx.entity:SetParent(owner.entity)
    fx.AnimState:SetBank(bank or BANK)
    fx.AnimState:SetBuild(bank or BANK)
    fx.AnimState:SetFinalOffset(offset)
    return fx
end

local function Pose(fx, clip, frame)
    if fx.clip ~= clip then
        fx.clip = clip
        fx.AnimState:PlayAnimation(clip)
        fx.AnimState:Pause()
    end
    fx.AnimState:SetFrame(frame)
    fx.AnimState:MakeFacingDirty()
    if not fx.visible_trail then
        fx:Show()
        fx.visible_trail = true
    end
end

local function Hide(fx)
    if fx and fx.visible_trail and fx:IsValid() then
        fx:Hide()
        fx.visible_trail = false
    end
end

-- Both layers use the same blade path. A new moon leaves only the shadow,
-- and a full moon leaves only the luminous cut. Keep dormant layers for reuse.
local function AttackLayer(fx, owner, offset, clip, frame, alpha, light)
    if alpha <= 0 then
        Hide(fx)
        return fx
    end
    if not (fx and fx:IsValid()) then
        fx = NewOverlay(owner, offset)
    end
    fx.AnimState:SetLightOverride(light)
    fx.AnimState:SetMultColour(1, 1, 1, alpha)
    Pose(fx, clip, frame)
    return fx
end

local function StopStream(t)
    Hide(t.stream)
    t.last_run = nil
end

local function Clear(t)
    if t.stream and t.stream:IsValid() then t.stream:Remove() end
    t.stream, t.last_run = nil, nil
    if t.slash and t.slash:IsValid() then
        t.slash:Remove()
    end
    if t.shadow and t.shadow:IsValid() then
        t.shadow:Remove()
    end
    for i, fx in ipairs(t.pool) do
        if fx:IsValid() then fx:Remove() end
        t.pool[i] = nil
    end
    t.owner, t.slash, t.shadow, t.x, t.cursor = nil, nil, nil, nil, 0
end

local function StopWake(t)
    if t.cursor == 0 then return end
    for _, fx in ipairs(t.pool) do
        Hide(fx)
        fx.born = nil
    end
    t.cursor = 0
end

local function UpdateWake(t, owner, clip)
    local x, y, z = owner.Transform:GetWorldPosition()
    local dist2 = t.x and ((x - t.x)^2 + (z - t.z)^2) or 0
    t.x, t.z = x, z
    if dist2 > 1 then
        -- Never join the two ends of a blink or a large position correction.
        StopWake(t)
        return
    end

    local now = GetTime()
    local rot = owner.Transform:GetRotation()
    if clip and dist2 >= .0001 then
        t.cursor = t.cursor % LENGTH + 1
        local fx = t.pool[t.cursor]
        if not (fx and fx:IsValid()) then
            fx = NewOverlay(owner, -1)
            fx.AnimState:SetLightOverride(.10)
            t.pool[t.cursor] = fx
        end
        -- Existing wisps retain their sampled brightness across phase changes.
        fx.wake_alpha = t.wake_alpha
        fx.x, fx.y, fx.z, fx.rot, fx.born = x, y, z, rot, now
        Pose(fx, "wake_" .. clip, owner.AnimState:GetCurrentAnimationFrame())
    end

    -- Keep each sample at its original world position and facing, while
    -- parented for consistent camera projection (as in Walter's sprint FX).
    for _, fx in ipairs(t.pool) do
        if fx.born and fx:IsValid() then
            local u = (now - fx.born) / LIFETIME
            if u >= 1 then
                Hide(fx)
                fx.born = nil
            else
                fx.Transform:SetPosition(owner.entity:WorldToLocalSpace(fx.x, fx.y + .14 * u, fx.z))
                fx.Transform:SetRotation(fx.rot - rot)
                fx.AnimState:MakeFacingDirty()
                fx.AnimState:SetMultColour(1, 1, 1, fx.wake_alpha * (1 - u)^1.5)
            end
        end
    end
end

-- A single player-relative foreground layer stays inside the head silhouette
-- even at high speed. Each pre/loop/pst frame has its own spine anchor.
local function UpdateStream(t, owner, clip)
    StopWake(t)
    local x, _, z = owner.Transform:GetWorldPosition()
    local d2 = t.x and ((x - t.x)^2 + (z - t.z)^2) or 0
    t.x, t.z = x, z
    local now = GetTime()
    if d2 > 1 then
        StopStream(t)
        return
    end
    if clip ~= "run_pst" then
        if d2 >= .0001 then t.last_run = now end
        if not t.last_run or now - t.last_run > 2 * FRAMES then
            StopStream(t)
            return
        end
    elseif not t.last_run or now - t.last_run > 10 * FRAMES then
        StopStream(t)
        return
    end
    if not (t.stream and t.stream:IsValid()) then
        t.stream = NewOverlay(owner, 3, STREAM)
        t.stream.AnimState:SetLightOverride(t.upgraded and .16 or .08)
    end
    t.stream.AnimState:SetMultColour(1, 1, 1, t.spine)
    Pose(t.stream, (t.upgraded and "stream_up_" or "stream_base_") .. clip,
        owner.AnimState:GetCurrentAnimationFrame())
end

local function AttackFrame(anim)
    -- The visual library uses a single timeline per move. The player's
    -- six-frame pre and the queued main clip each start counting at zero.
    if anim:IsCurrentAnimation("wili_scimitar_guard_atk") then
        return "stab", anim:GetCurrentAnimationFrame() + 6
    elseif anim:IsCurrentAnimation("wili_scimitar_spin_atk_pre") then
        return "sweep", anim:GetCurrentAnimationFrame()
    elseif anim:IsCurrentAnimation("wili_scimitar_spin_atk") then
        return "sweep", anim:GetCurrentAnimationFrame() + 6
    end
end

local function Update(t, edge)
    local owner = edge.entity:GetParent()
    if not (owner and owner:IsValid() and owner.prefab == "wili" and owner.AnimState
            and not edge:IsAsleep() and not owner:IsAsleep() and owner.entity:IsVisible()) then
        if t.owner then Clear(t) end
        return
    end
    if t.owner ~= owner then
        if t.owner then Clear(t) end
        t.owner = owner
    end

    local anim = owner.AnimState
    local attack, frame = AttackFrame(anim)
    if attack then
        StopStream(t)
        StopWake(t)
        t.x = nil
        frame = math.min(24, frame)
        t.shadow = AttackLayer(t.shadow, owner, 1, t.prefix .. "dark_" .. attack,
            frame, 1 - t.alpha^2, .16)
        t.slash = AttackLayer(t.slash, owner, 2, t.prefix .. attack, frame, t.alpha, t.light)
        return
    end
    Hide(t.shadow)
    Hide(t.slash)

    local rider = owner.replica and owner.replica.rider
    if rider and rider:IsRiding() then
        StopStream(t)
        StopWake(t)
        t.x = nil
        return
    end
    for _, clip in ipairs(RUN) do
        if anim:IsCurrentAnimation(clip) then
            UpdateStream(t, owner, clip)
            return
        end
    end
    StopStream(t)
    for _, clip in ipairs(WALK) do
        if anim:IsCurrentAnimation(clip) or
            (anim:GetBankHash() == FITTED and anim:IsCurrentAnimation("wili_scimitar_" .. clip)) then
            UpdateWake(t, owner, clip)
            return
        end
    end
    if anim:IsCurrentAnimation("wili_scimitar_idle_loop") or anim:IsCurrentAnimation("idle_loop") then
        UpdateWake(t, owner, nil)
    else
        -- Includes stab prep, interruptions, other attacks and mounted clips.
        StopWake(t)
        t.x = nil
    end
end

local function Attach(edge, upgraded, phases, moon_edge_alpha, spine_flame_alpha, moon_edge_light_for)
    edge:AddComponent("updatelooper")
    local looper = edge.components.updatelooper
    local t
    local function PostUpdate(inst)
        -- Either follower can arrive before its parent or first animation.
        -- Follow the replicated edge clip, including cave phases. Keep the
        -- last confirmed phase while a replacement clip is still in transit.
        if not t or not inst.AnimState:IsCurrentAnimation(t.held) then
            for _, phase in ipairs(phases) do
                local held = "held_a_" .. phase
                if inst.AnimState:IsCurrentAnimation(held) then
                    if not t then
                        t = { upgraded = upgraded, prefix = upgraded and "prism_" or "silver_", pool = {}, cursor = 0 }
                        inst:ListenForEvent("onremove", function() Clear(t) end)
                    end
                    t.held = held
                    t.alpha = moon_edge_alpha[phase]
                    t.light = moon_edge_light_for(phase, upgraded)
                    t.spine = spine_flame_alpha[phase]
                    t.wake_alpha = .60 * (spine_flame_alpha[phase] / .86)
                    break
                elseif inst.AnimState:IsCurrentAnimation("held_b_" .. phase) then
                    if t then Clear(t) end
                    looper:RemovePostUpdateFn(PostUpdate)
                    return
                end
            end
        end
        if t then Update(t, inst) end
    end
    looper:AddPostUpdateFn(PostUpdate)
end

return { Attach = Attach }
