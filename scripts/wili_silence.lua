-- Silent assassin voice & speech controller for Wili.
-- Mutes all character vocal audio (talk, hurt, death, yawn, emote, sinking,
-- ghost howl/voice) and suppresses character speech bubbles and talk/mime
-- gestures, while preserving combat/skill/environment SFX (e.g. coup de grace,
-- blink, gem drop, physical hit impact), multiplayer chat (Y/U), and essential
-- gameplay restriction prompts (such as Lv.4 Shadow Maul upgrade validation
-- and eyebone/star-sky pickup refusal).

local SILENT_VOICE_PATH = "__wili_silent__/"
local SILENT_VOICE_PREFIX = string.lower(SILENT_VOICE_PATH)

local MUTED_EXACT_SOUNDS = {
    ["dontstarve/ghost/ghost_howl"] = true,
    ["dontstarve/ghost/ghost_girl_howl"] = true,
}

local MUTED_CHANNELS = {
    talk = true,
    emotesoundloop = true,
}

local tracked_emitters = setmetatable({}, { __mode = "k" })
local hooked_emitter_classes = setmetatable({}, { __mode = "k" })

local function is_muted_voice_sound(soundpath, channel)
    if channel ~= nil and MUTED_CHANNELS[channel] then
        return true
    end
    if type(soundpath) ~= "string" or soundpath == "" then
        return false
    end
    local lower = string.lower(soundpath)
    if MUTED_EXACT_SOUNDS[lower] then
        return true
    end
    if string.sub(lower, 1, #SILENT_VOICE_PREFIX) == SILENT_VOICE_PREFIX then
        return true
    end
    if string.find(lower, "^dontstarve[^/]*/characters/willow/") ~= nil
        or string.find(lower, "^dontstarve[^/]*/characters/wili/") ~= nil then
        return true
    end
    return false
end

local function get_emitter_class(emitter)
    if emitter == nil then
        return nil
    end
    local mt = getmetatable(emitter)
    if type(mt) == "table" and type(mt.__index) == "table" then
        return mt.__index
    end
    local global_cls = rawget(_G, "SoundEmitter")
    if type(global_cls) == "table" then
        return global_cls
    end
    if type(emitter) == "table" then
        return emitter
    end
    return nil
end

local function install_sound_hooks(emitter)
    local cls = get_emitter_class(emitter)
    if cls == nil or hooked_emitter_classes[cls] then
        return
    end
    local orig_PlaySound = cls.PlaySound
    if orig_PlaySound == nil then
        return
    end
    local orig_PlaySoundWithParams = cls.PlaySoundWithParams
    hooked_emitter_classes[cls] = true

    cls.PlaySound = function(self, soundpath, channel, ...)
        if tracked_emitters[self] and is_muted_voice_sound(soundpath, channel) then
            return
        end
        return orig_PlaySound(self, soundpath, channel, ...)
    end

    if orig_PlaySoundWithParams ~= nil then
        cls.PlaySoundWithParams = function(self, soundpath, ...)
            if tracked_emitters[self] and is_muted_voice_sound(soundpath, nil) then
                return
            end
            return orig_PlaySoundWithParams(self, soundpath, ...)
        end
    end
end

local function match_string_or_table(text, entry)
    if entry == nil or text == nil then
        return false
    end
    if type(entry) == "string" then
        return text == entry
    end
    if type(entry) == "table" then
        for _, v in pairs(entry) do
            if type(v) == "string" and text == v then
                return true
            end
        end
    end
    return false
end

local function is_essential_gameplay_prompt(text)
    if type(text) ~= "string" or text == "" then
        return false
    end
    local strings = rawget(_G, "STRINGS")
    local chars = strings ~= nil and strings.CHARACTERS or nil
    if chars == nil then
        return false
    end

    local wili = chars.WILI
    if wili ~= nil then
        if match_string_or_table(text, wili.ANNOUNCE_WILI_NO_FOLLOWERS) then
            return true
        end
        local build_fail = wili.ACTIONFAIL ~= nil and wili.ACTIONFAIL.BUILD or nil
        if build_fail ~= nil and match_string_or_table(text, build_fail.WILI_NEED_MAX_SHADOW_BATTLEAXE) then
            return true
        end
    end

    local generic = chars.GENERIC
    if generic ~= nil then
        local build_fail = generic.ACTIONFAIL ~= nil and generic.ACTIONFAIL.BUILD or nil
        if build_fail ~= nil and match_string_or_table(text, build_fail.WILI_NEED_MAX_SHADOW_BATTLEAXE) then
            return true
        end
    end

    return false
end

local function script_is_essential_prompt(script)
    if type(script) == "string" then
        return is_essential_gameplay_prompt(script)
    end
    if type(script) == "table" and #script > 0 then
        for _, line in ipairs(script) do
            local msg = type(line) == "table" and line.message or nil
            if not is_essential_gameplay_prompt(msg) then
                return false
            end
        end
        return true
    end
    return false
end

local function strip_line_anims(script)
    if type(script) ~= "table" then
        return script
    end
    local copy = {}
    for i, line in ipairs(script) do
        if type(line) == "table" then
            local entry = {}
            for k, v in pairs(line) do
                entry[k] = v
            end
            entry.noanim = true
            copy[i] = entry
        else
            copy[i] = line
        end
    end
    return copy
end

local function install_talker_filter(inst)
    local talker = inst.components ~= nil and inst.components.talker or nil
    if talker == nil or talker._wili_silence_wrapped then
        return
    end
    talker._wili_silence_wrapped = true
    local orig_say = talker.Say

    talker.Say = function(self, script, time, noanim, force, nobroadcast, colour, text_filter_context, original_author_netid, onfinishedlinesfn, sgparam)
        local world = rawget(_G, "TheWorld")
        local chat_ctx = rawget(_G, "TEXT_FILTER_CTX_CHAT")

        local is_player_chat = chat_ctx ~= nil and text_filter_context == chat_ctx
        local is_client_replicated = world ~= nil and not world.ismastersim and nobroadcast == true
        local is_allowed = inst._wili_allow_hint == true
            or is_player_chat
            or is_client_replicated
            or script_is_essential_prompt(script)

        if not is_allowed then
            if onfinishedlinesfn ~= nil then
                onfinishedlinesfn(self.inst)
            end
            return
        end

        return orig_say(
            self,
            strip_line_anims(script),
            time,
            true,
            force,
            nobroadcast,
            colour,
            text_filter_context,
            original_author_netid,
            onfinishedlinesfn,
            sgparam
        )
    end
end

local function SayGameplayHint(inst, message, time)
    if inst == nil or message == nil or message == "" then
        return
    end
    local talker = inst.components ~= nil and inst.components.talker or nil
    if talker == nil then
        return
    end
    local prev = inst._wili_allow_hint
    inst._wili_allow_hint = true
    local ok, err = pcall(talker.Say, talker, message, time, true)
    inst._wili_allow_hint = prev
    if not ok then
        error(err)
    end
end

local function common_init(inst)
    inst.talker_path_override = SILENT_VOICE_PATH
    inst.soundsname = "wili"

    local emitter = inst.SoundEmitter
    if emitter ~= nil then
        install_sound_hooks(emitter)
        tracked_emitters[emitter] = true
        inst:ListenForEvent("onremove", function()
            tracked_emitters[emitter] = nil
        end)
    end

    install_talker_filter(inst)
end

local function master_init(inst)
    inst.talker_path_override = SILENT_VOICE_PATH
    inst.soundsname = "wili"
    install_talker_filter(inst)
end

local function wrap_ontalk_handler(handler, swallow_return)
    if handler == nil or handler._wili_silence_wrapped then
        return
    end
    local old_fn = handler.fn
    handler._wili_silence_wrapped = true
    handler.fn = function(inst, data, ...)
        if inst ~= nil and inst.prefab == "wili" then
            -- Preserve physical close-inspect tool interaction; suppress all
            -- talking/mime states, per-state dial loops, and queued talk anims.
            if data ~= nil and data.sgparam ~= nil and data.sgparam.closeinspect then
                return old_fn(inst, data, ...)
            end
            return swallow_return
        end
        return old_fn(inst, data, ...)
    end
end

local function guard_silent_state(state, clear_buffered_action)
    if state == nil or state.onenter == nil or state._wili_silence_wrapped then
        return
    end
    local old_onenter = state.onenter
    state._wili_silence_wrapped = true
    state.onenter = function(inst, ...)
        if inst ~= nil and inst.prefab == "wili" then
            if clear_buffered_action and inst.ClearBufferedAction ~= nil then
                inst:ClearBufferedAction()
            end
            if inst.sg ~= nil then
                inst.sg:GoToState("idle", true)
            end
            return
        end
        return old_onenter(inst, ...)
    end
end

local function is_refused_food(inst, obj)
    if inst == nil or obj == nil then
        return false
    end
    if obj.prefab == "winter_food4" then
        return true
    end
    if obj.HasTag ~= nil and obj:HasTag("soul") and inst.HasTag ~= nil and not inst:HasTag("souleater") then
        return true
    end
    local eater = inst.components ~= nil and inst.components.eater or nil
    local edible = obj.components ~= nil and obj.components.edible or nil
    if eater ~= nil and edible ~= nil and eater.PrefersToEat ~= nil and not eater:PrefersToEat(obj) then
        return true
    end
    return false
end

local function guard_eat_state(state, fallback_state)
    if state == nil or state.onenter == nil or state._wili_eat_guarded then
        return
    end
    local old_onenter = state.onenter
    state._wili_eat_guarded = true
    state.onenter = function(inst, foodinfo, ...)
        if inst ~= nil and inst.prefab == "wili" then
            local buffaction = inst.GetBufferedAction ~= nil and inst:GetBufferedAction() or nil
            local feed = (type(foodinfo) == "table" and foodinfo.feed)
                or (buffaction ~= nil and (buffaction.target or buffaction.invobject))
                or nil
            if is_refused_food(inst, feed) and (type(foodinfo) ~= "table" or foodinfo.feed == nil) then
                if inst.ClearBufferedAction ~= nil then
                    inst:ClearBufferedAction()
                end
                if inst.sg ~= nil then
                    inst.sg:GoToState(fallback_state, true)
                end
                return
            end
        end
        return old_onenter(inst, foodinfo, ...)
    end
end

local function wrap_eat_action_handler(sg)
    if sg == nil or sg.actionhandlers == nil then
        return
    end
    local actions = rawget(_G, "ACTIONS")
    local eat_action = actions ~= nil and actions.EAT or nil
    local handler = eat_action ~= nil and sg.actionhandlers[eat_action] or nil
    if handler == nil or handler.deststate == nil or handler._wili_silence_wrapped then
        return
    end
    local old_deststate = handler.deststate
    handler._wili_silence_wrapped = true
    handler.deststate = function(inst, action, ...)
        if inst ~= nil and inst.prefab == "wili" and action ~= nil then
            local obj = action.target or action.invobject
            if is_refused_food(inst, obj) then
                return nil
            end
        end
        return old_deststate(inst, action, ...)
    end
end

local function install_stategraph(sg)
    if sg == nil then
        return
    end
    wrap_eat_action_handler(sg)

    if sg.events ~= nil then
        wrap_ontalk_handler(sg.events.ontalk, nil)

        local wonteatfood = sg.events.wonteatfood
        if wonteatfood ~= nil and not wonteatfood._wili_silence_wrapped then
            local old_fn = wonteatfood.fn
            wonteatfood._wili_silence_wrapped = true
            wonteatfood.fn = function(inst, data, ...)
                if inst ~= nil and inst.prefab == "wili" then
                    -- Stay silent and stoic instead of entering the 2-second
                    -- refuseeat / mounted dial_loop rejection animation.
                    return
                end
                return old_fn(inst, data, ...)
            end
        end
    end

    if sg.states ~= nil then
        for _, state in pairs(sg.states) do
            if state ~= nil and state.events ~= nil and state.events.ontalk ~= nil then
                wrap_ontalk_handler(state.events.ontalk, true)
            end
        end
        guard_silent_state(sg.states.refuseeat, true)
        guard_silent_state(sg.states.talk, false)
        guard_silent_state(sg.states.mime, false)
        guard_eat_state(sg.states.quickeat, "idle")
        guard_eat_state(sg.states.eat, "idle")
        guard_eat_state(sg.states.float_quickeat, "float")
        guard_eat_state(sg.states.float_eat, "float")
    end
end

local function install_client_stategraph(sg)
    if sg == nil then
        return
    end
    wrap_eat_action_handler(sg)
    if sg.states ~= nil then
        guard_eat_state(sg.states.quickeat, "idle")
        guard_eat_state(sg.states.eat, "idle")
        guard_eat_state(sg.states.float_quickeat, "float")
        guard_eat_state(sg.states.float_eat, "float")
    end
end

local function install_action_picker(picker, inst)
    local target = inst or (picker ~= nil and picker.inst or nil)
    if picker == nil or target == nil or target.prefab ~= "wili" then
        return
    end
    if picker._wili_silence_wrapped or picker.SortActionList == nil then
        return
    end
    picker._wili_silence_wrapped = true
    local old_sort = picker.SortActionList
    picker.SortActionList = function(self, actions, act_target, useitem, ...)
        local ret = old_sort(self, actions, act_target, useitem, ...)
        if ret == nil or #ret == 0 then
            return ret
        end
        local global_actions = rawget(_G, "ACTIONS")
        local eat_action = global_actions ~= nil and global_actions.EAT or nil
        if eat_action == nil then
            return ret
        end
        for i = #ret, 1, -1 do
            local ba = ret[i]
            if ba ~= nil and ba.action == eat_action then
                local obj = ba.target or ba.invobject
                if is_refused_food(self.inst, obj) then
                    table.remove(ret, i)
                end
            end
        end
        return ret
    end
end

return {
    SILENT_VOICE_PATH = SILENT_VOICE_PATH,
    common_init = common_init,
    master_init = master_init,
    install_stategraph = install_stategraph,
    install_client_stategraph = install_client_stategraph,
    install_action_picker = install_action_picker,
    SayGameplayHint = SayGameplayHint,
    is_muted_voice_sound = is_muted_voice_sound,
    is_essential_gameplay_prompt = is_essential_gameplay_prompt,
}
