local KNOWN_CLIPS = require "wili_body_fit_clips"

local BODY_BANK = "wili_body_fit"
local native = hash("wilson")
local fitted = hash(BODY_BANK)

local known_hashes = nil
local tracked = setmetatable({}, { __mode = "k" })
local hooked_classes = setmetatable({}, { __mode = "k" })

local function has_fitted_clip(anim)
    local t = type(anim)
    if t == "string" then
        return KNOWN_CLIPS[anim] == true
    end
    if t == "number" then
        if known_hashes == nil then
            known_hashes = {}
            for name in pairs(KNOWN_CLIPS) do
                known_hashes[hash(name)] = true
            end
        end
        return known_hashes[anim] == true
    end
    return true
end

local function get_anim_class(anim)
    if anim == nil then
        return nil
    end
    local mt = getmetatable(anim)
    if type(mt) == "table" and type(mt.__index) == "table" then
        return mt.__index
    end
    local global_cls = rawget(_G, "AnimState")
    if type(global_cls) == "table" then
        return global_cls
    end
    if type(anim) == "table" then
        return anim
    end
    return nil
end

local GUARD_LOOP = "wili_scimitar_idle_loop"

local function is_guard_weapon(item)
    return item ~= nil and (item.prefab == "scimitar" or item.prefab == "scimitar_upgraded")
end

-- Only substitute an actual slow-walk request. Wilson normally requests
-- run_* even at reduced speeds. Leave that choice and the SG clock alone.
local WALK = {
    walk_pre = "wili_scimitar_walk_pre",
    walk_loop = "wili_scimitar_walk_loop",
    walk_pst = "wili_scimitar_walk_pst",
}
local WALK_STATES = { walk_start = true, walk = true, walk_stop = true,
                      run_start = true, run = true, run_stop = true }

-- nil excludes nonlocal players, special movement modes and foreign banks.
local function walk_hand(inst)
    local state = inst.sg and inst.sg.currentstate
    if not (state and WALK_STATES[state.name]) or inst.prefab ~= "wili"
        or inst.AnimState:GetBankHash() ~= fitted or inst:HasTag("playerghost")
        or inst:HasTag("wereplayer") then
        return
    end
    local rider = inst.components.rider or inst.replica.rider
    local inv = inst.components.inventory or inst.replica.inventory
    if not inv or (rider and rider:IsRiding()) or inv:IsHeavyLifting()
        or (inst.IsChannelCasting and inst:IsChannelCasting()) then
        return
    end
    return is_guard_weapon(inv:GetEquippedItem(EQUIPSLOTS.HANDS))
end

-- A hand swap need not restart a movement state. Only reconstruct a queue
-- that we know is the standard loop + soft stop. Never flush a mod's queue.
local function refresh_walk(inst, data)
    if data and data.eslot ~= EQUIPSLOTS.HANDS then return end
    local anim = inst.AnimState
    local st = tracked[anim]
    local walk = st and st.walk
    if not walk then return end
    local guard = walk_hand(inst)
    if guard == nil then return end
    local base, loop = walk.base, walk.loop
    if walk.stop and (anim:IsCurrentAnimation("walk_pst") or anim:IsCurrentAnimation(WALK.walk_pst)) then
        base, loop = "walk_pst", false
    end
    if not anim:IsCurrentAnimation(guard and base or WALK[base]) then return end

    local time = anim:GetCurrentAnimationTime()
    anim:PlayAnimation(base, loop)
    anim:SetTime(time)
    if walk.stop and base == "walk_loop" then
        anim:PushAnimation("walk_pst", false)
    end
end

local function is_idle_loop(anim)
    return anim:IsCurrentAnimation("idle_loop") or anim:IsCurrentAnimation(GUARD_LOOP)
end

-- Only replace an ordinary loop actually selected by the local idle state.
-- This includes loops queued behind run_pst. Remote players have no local SG.
local function idle_loop(inst)
    local sg = inst.sg
    if sg == nil or sg.currentstate == nil or sg.currentstate.name ~= "idle"
        or inst:HasTag("playerghost") or inst:HasTag("wereplayer") then
        return
    end
    local bank = inst.AnimState:GetBankHash()
    local rider = inst.components.rider or inst.replica.rider
    if (bank ~= native and bank ~= fitted) or (rider and rider:IsRiding()) then
        return
    end
    local inventory = inst.components.inventory or inst.replica.inventory
    local item = inventory and inventory:GetEquippedItem(EQUIPSLOTS.HANDS)
    sg.statemem.wili_idle_loop = true
    return is_guard_weapon(item) and GUARD_LOOP or "idle_loop"
end

-- A predicted pickup or run stop can queue a loop before the hand changes.
-- Recheck only if the swap crosses the guard boundary. Leave the transition
-- intact, and drop the check as soon as its idle state has been superseded.
local refresh_idle
local function check_queued_idle(inst, mem)
    if inst.sg and inst.sg.statemem == mem then
        mem.wili_check_pending = nil
        refresh_idle(inst)
    end
end

refresh_idle = function(inst, data)
    if (data and data.eslot ~= EQUIPSLOTS.HANDS) or not (inst.sg and inst.sg.statemem.wili_idle_loop) then
        return
    end
    local anim, mem = inst.AnimState, inst.sg.statemem
    local clip = idle_loop(inst)
    if not clip then return end
    if is_idle_loop(anim) then
        mem.wili_queued_idle = nil
        if not anim:IsCurrentAnimation(clip) then
            local frame = anim:GetCurrentAnimationFrame()
            anim:PlayAnimation(clip, true)
            anim:SetFrame(frame)
        end
    elseif mem.wili_queued_idle and mem.wili_queued_idle ~= clip and not mem.wili_check_pending then
        mem.wili_check_pending = true
        inst:DoTaskInTime(FRAMES, check_queued_idle, mem)
    end
end

local function install_anim_hooks(anim)
    local cls = get_anim_class(anim)
    if cls == nil or hooked_classes[cls] then
        return
    end
    local orig_GetBankHash = cls.GetBankHash
    local orig_SetBank = cls.SetBank
    local orig_PlayAnimation = cls.PlayAnimation
    if orig_GetBankHash == nil or orig_SetBank == nil or orig_PlayAnimation == nil then
        return
    end
    local orig_PushAnimation = cls.PushAnimation
    local orig_SetPercent = cls.SetPercent
    local orig_SetBankAndPlayAnimation = cls.SetBankAndPlayAnimation
    local orig_AnimDone = cls.AnimDone

    hooked_classes[cls] = true

    -- Temporarily fall back to native "wilson" whenever a third-party mod (e.g.
    -- throw_heavy) or a newer game update plays a clip absent from wili_body_fit,
    -- and restore wili_body_fit automatically once a known clip starts again.
    local function sync_bank_for_clip(self, st, clip, allow_restore)
        local bank = orig_GetBankHash(self)
        if bank == fitted and not has_fitted_clip(clip) then
            orig_SetBank(self, "wilson")
            st.fallback = true
        elseif allow_restore and st.fallback and bank == native and has_fitted_clip(clip) then
            st.fallback = false
            orig_SetBank(self, BODY_BANK)
        end
    end

    cls.PlayAnimation = function(self, clip, ...)
        local st = tracked[self]
        if st ~= nil then
            local sg = st.owner.sg
            if sg and sg.statemem then sg.statemem.wili_queued_idle = nil end
            if clip == "idle_loop" then clip = idle_loop(st.owner) or clip end
            sync_bank_for_clip(self, st, clip, true)
            st.walk = nil
            if WALK[clip] then
                local guard = walk_hand(st.owner)
                if guard ~= nil then
                    st.walk = { base = clip, loop = (...) }
                    if guard then clip = WALK[clip] end
                end
            end
        end
        return orig_PlayAnimation(self, clip, ...)
    end

    if orig_SetPercent ~= nil then
        cls.SetPercent = function(self, clip, ...)
            local st = tracked[self]
            if st ~= nil then
                st.walk = nil
                sync_bank_for_clip(self, st, clip, true)
            end
            return orig_SetPercent(self, clip, ...)
        end
    end

    if orig_PushAnimation ~= nil then
        cls.PushAnimation = function(self, clip, ...)
            local st = tracked[self]
            if st ~= nil then
                if clip == "idle_loop" then
                    local chosen = idle_loop(st.owner)
                    if chosen then
                        clip = chosen
                        st.owner.sg.statemem.wili_queued_idle = chosen
                    end
                end
                local can_restore = orig_AnimDone ~= nil and orig_AnimDone(self)
                sync_bank_for_clip(self, st, clip, can_restore)
                local walk = st.walk
                if walk then
                    local guard = walk_hand(st.owner)
                    if guard ~= nil and walk.base == "walk_loop" and not walk.stop
                        and clip == "walk_pst" and (...) == false then
                        walk.stop = true
                        if guard then clip = WALK.walk_pst end
                    else
                        st.walk = nil
                    end
                end
            end
            return orig_PushAnimation(self, clip, ...)
        end
    end

    cls.SetBank = function(self, bank, ...)
        local st = tracked[self]
        if st ~= nil then
            st.walk = nil
            st.fallback = false
        end
        return orig_SetBank(self, bank, ...)
    end

    if orig_SetBankAndPlayAnimation ~= nil then
        cls.SetBankAndPlayAnimation = function(self, bank, clip, ...)
            local st = tracked[self]
            if st ~= nil then
                st.walk = nil
                st.fallback = false
                if (bank == BODY_BANK or bank == fitted) and not has_fitted_clip(clip) then
                    orig_SetBankAndPlayAnimation(self, "wilson", clip, ...)
                    st.fallback = true
                    return
                end
            end
            return orig_SetBankAndPlayAnimation(self, bank, clip, ...)
        end
    end
end

local function select_body(inst)
    local anim = inst.AnimState
    if anim == nil then
        return false
    end
    local st = tracked[anim]
    if st ~= nil and st.fallback then
        return false
    end
    if anim:GetBankHash() == native then
        anim:SetBank(BODY_BANK)
        return true
    end
end

local function common_init(inst)
    local anim = inst.AnimState
    if anim ~= nil then
        install_anim_hooks(anim)
        tracked[anim] = { fallback = false, owner = inst }
        inst:ListenForEvent("equip", refresh_idle)
        inst:ListenForEvent("unequip", refresh_idle)
        inst:ListenForEvent("refreshinventory", refresh_idle)
        inst:ListenForEvent("equip", refresh_walk)
        inst:ListenForEvent("unequip", refresh_walk)
        inst:ListenForEvent("refreshinventory", refresh_walk)
        inst:ListenForEvent("onremove", function()
            tracked[anim] = nil
        end)
    end
    -- player_common sets the default bank before the character's common init,
    -- and installs the stategraph later. The first pose can use our bank too.
    select_body(inst)
    inst:ListenForEvent("dismounted", select_body)
end

local function master_init(inst)
    -- Revival and skin refresh both call this public player hook. Let native
    -- ghost, mount and other special skins keep any bank the game selected,
    -- and preserve an active custom-clip fallback until that clip finishes.
    local apply_skin = inst.ApplySkinOverrides
    inst.ApplySkinOverrides = function(player, ...)
        local anim = player.AnimState
        local st = anim ~= nil and tracked[anim] or nil
        local was_fallback = st ~= nil and st.fallback and anim:GetBankHash() == native
        apply_skin(player, ...)
        if was_fallback and anim:GetBankHash() == native then
            st.fallback = true
        else
            select_body(player)
        end
    end
end

local function restore_on_exit(state)
    if state == nil then return end
    local leave = state.onexit
    state.onexit = function(inst, ...)
        if leave then leave(inst, ...) end
        if inst.prefab == "wili" then select_body(inst) end
    end
end

local function restore_chair_animation(state, name)
    if state == nil then return end
    local enter = state.onenter
    state.onenter = function(inst, ...)
        enter(inst, ...)
        -- These two chair transitions explicitly select the Wilson bank AND
        -- start a single clip. All native physics and timing have already run.
        if inst.prefab == "wili" and inst.sg.currentstate == state and inst.AnimState:IsCurrentAnimation(name) then
            local time = inst.AnimState:GetCurrentAnimationTime()
            if select_body(inst) then
                inst.AnimState:PlayAnimation(name)
                inst.AnimState:SetTime(time)
            end
        end
    end
end

local function install(sg)
    for _, name in ipairs({"sit_jumpon", "sitting", "stop_sitting", "sit_jumpoff"}) do
        restore_on_exit(sg.states[name])
    end
    restore_chair_animation(sg.states.sit_jumpoff, "sit_jump_off")
    restore_chair_animation(sg.states.stop_sitting_pst, "sit_off_pst")
end

local function is_player_bank(bank)
    return bank == native or bank == fitted
end

return {
    GUARD_LOOP = GUARD_LOOP,
    is_guard_weapon = is_guard_weapon,
    is_idle_loop = is_idle_loop,
    common_init = common_init,
    master_init = master_init,
    install = install,
    is_player_bank = is_player_bank,
    has_fitted_clip = has_fitted_clip,
}
