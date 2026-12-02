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
            sync_bank_for_clip(self, st, clip, true)
        end
        return orig_PlayAnimation(self, clip, ...)
    end

    if orig_SetPercent ~= nil then
        cls.SetPercent = function(self, clip, ...)
            local st = tracked[self]
            if st ~= nil then
                sync_bank_for_clip(self, st, clip, true)
            end
            return orig_SetPercent(self, clip, ...)
        end
    end

    if orig_PushAnimation ~= nil then
        cls.PushAnimation = function(self, clip, ...)
            local st = tracked[self]
            if st ~= nil then
                local can_restore = orig_AnimDone ~= nil and orig_AnimDone(self)
                sync_bank_for_clip(self, st, clip, can_restore)
            end
            return orig_PushAnimation(self, clip, ...)
        end
    end

    cls.SetBank = function(self, bank, ...)
        local st = tracked[self]
        if st ~= nil then
            st.fallback = false
        end
        return orig_SetBank(self, bank, ...)
    end

    if orig_SetBankAndPlayAnimation ~= nil then
        cls.SetBankAndPlayAnimation = function(self, bank, clip, ...)
            local st = tracked[self]
            if st ~= nil then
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
        tracked[anim] = { fallback = false }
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
    common_init = common_init,
    master_init = master_init,
    install = install,
    is_player_bank = is_player_bank,
    has_fitted_clip = has_fitted_clip,
}
