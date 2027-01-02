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
local CARRY_LOOP = "wili_carry_idle_loop"

local function is_guard_weapon(item)
    return item ~= nil and (item.prefab == "scimitar" or item.prefab == "scimitar_upgraded")
end

-- Keep the normal grip and the empty-hand fallback on the weapon run.
local GAIT = {
    run_pre = "wili_scimitar_run_pre",
    run_loop = "wili_scimitar_run_loop",
    run_pst = "wili_scimitar_run_pst",
    walk_pre = "wili_scimitar_walk_pre",
    walk_loop = "wili_scimitar_walk_loop",
    walk_pst = "wili_scimitar_walk_pst",
}
local CARRY = {}
for base in pairs(GAIT) do CARRY[base] = "wili_carry_" .. base end
local STOP = { walk_loop = "walk_pst", run_loop = "run_pst" }
local WALK_STATES = { walk_start = true, walk = true, walk_stop = true }
local RUN_STATES = { run_start = true, run = true, run_stop = true }
local RUN = { run_pre = true, run_loop = true, run_pst = true }
local WEAPON_RUN = {}
for base in pairs(RUN) do WEAPON_RUN[base] = "wili_weapon_" .. base end

-- Regular crowns sit lower. Keep masks, eyepieces and open-top ornaments
-- at half the extra depth (_ba and _fb); their artwork targets the face or
-- full hair silhouette. The caddie and spiked hats have custom brim pivots.
local HAT_FITS = {
    balloonhat = { base = "_ct" },
    bat_bosscorpsehat = { base = "_bb" },
    dragonheadhat = { base = "_fa" },
    featherhat = { base = "_fa" },
    footballhat = { base = "_ct", footballhat_hockey = "_fa",
        footballhat_adventure = "_ba", footballhat_rw_gustree = "_ba" },
    mask_queenhat = { base = "_ba" },
    mask_treehat = { base = "_ba" },
    molehat = { base = "_fb", molehat_goggles = "_ba" },
    polly_rogershat = { base = "_fa" },
    rainhat = { rainhat_cowboy = "_ct" },
    tophat = { base = "_ct", tophat_minigolf_green = "_gf", tophat_minigolf_purple = "_gf", tophat_minigolf_red = "_gf", tophat_spiked = "_sp", tophat_western = "_ct" },
    walrushat = { walrushat_minigolf_green = "_gf", walrushat_minigolf_purple = "_gf", walrushat_minigolf_red = "_gf" },
    walterhat = { walterhat_20s = "_fa", walterhat_ancient = "_fa" },
    winterhat = { winterhat_plum_pudding = "_bb", winterhat_rooster = "_bb", winterhat_rooster_alt = "_bb" },
    yoth_knighthat = { base = "_ct" },
}
-- Inventory replicas can arrive before the open_top_hat tag is available.
for _, prefab in ipairs({
    "earmuffshat", "ruinshat", "flowerhat", "kelphat", "eyebrellahat",
    "goggleshat", "mermhat", "alterguardianhat", "scrap_monoclehat",
    "roseglasseshat", "ghostflowerhat", "shadow_thrall_parasitehat",
}) do
    HAT_FITS[prefab] = { base = "_ba" }
end
for _, prefab in ipairs({ "wathgrithrhat", "wathgrithr_improvedhat" }) do
    HAT_FITS[prefab] = {
        [prefab .. "_flower"] = "_ba", [prefab .. "_lunar"] = "_ba",
        [prefab .. "_valkyrie"] = "_ba",
    }
end
for _, prefab in ipairs({
    "deserthat", "moonstorm_goggleshat", "nutrientsgoggleshat",
    "plantregistryhat", "inspectacleshat", "eyemaskhat", "batnosehat",
}) do
    HAT_FITS[prefab] = { base = "_fb" }
end
local HAT_STYLES = { "_ct", "_sp", "_fa", "_ba", "_fb", "_bb", "_gf" }
local function hat_suffix(inv)
    local hat = EQUIPSLOTS.HEAD and inv:GetEquippedItem(EQUIPSLOTS.HEAD)
    if not (hat and hat.prefab) then return "" end
    local map = HAT_FITS[hat.prefab]
    if map then
        -- Skin names can differ from their animation build. Unlisted skins
        -- inherit their prefab's fit instead of reverting to the generic one.
        local name = hat.GetSkinName and hat:GetSkinName()
        local build = hat.GetSkinBuild and hat:GetSkinBuild()
        local style = map[name] or map[build] or map[hat.skinname]
        if style then return style end
    end
    if hat.HasTag and hat:HasTag("open_top_hat") then return "_ba" end
    if map and map.base then return map.base end
    if string.sub(hat.prefab, 1, 5) == "mask_" then return "_fb" end
    return ""
end

local hat_gaits, variants_for = {}, {}
local function bind_variants(name)
    if variants_for[name] then return variants_for[name] end
    local names = {}
    for i, suffix in ipairs(HAT_STYLES) do names[i] = name .. suffix end
    variants_for[name] = names
    return names
end
for _, set in ipairs({ GAIT, CARRY, WEAPON_RUN }) do
    local variants = { [""] = set }
    for _, suffix in ipairs(HAT_STYLES) do variants[suffix] = {} end
    for base, name in pairs(set) do
        local names = bind_variants(name)
        for i, suffix in ipairs(HAT_STYLES) do variants[suffix][base] = names[i] end
    end
    hat_gaits[set] = variants
end

local function playing_variant(anim, name)
    if anim:IsCurrentAnimation(name) then return true end
    for _, clip in ipairs(variants_for[name]) do
        if anim:IsCurrentAnimation(clip) then return true end
    end
    return false
end

local function is_guard_loop(anim)
    return playing_variant(anim, GUARD_LOOP)
end

-- nil excludes nonlocal players, special movement modes and foreign banks.
local function walk_set(inst, base)
    local sg = inst.sg
    local state = sg and sg.currentstate
    if not state then return end
    if RUN[base] then
        -- Run animations are also used outside ordinary locomotion (acting,
        -- mounts and transformations). Both Wilson graphs set normal here.
        if not (RUN_STATES[state.name] and sg.statemem and sg.statemem.normal) then return end
    elseif not (WALK_STATES[state.name] or RUN_STATES[state.name]) then
        return
    end
    if inst.prefab ~= "wili"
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
    local hand = inv:GetEquippedItem(EQUIPSLOTS.HANDS)
    local set = is_guard_weapon(hand) and GAIT
        or (RUN[base] and hand and hand:HasTag("weapon") and WEAPON_RUN) or CARRY
    return hat_gaits[set][hat_suffix(inv)]
end

local function playing_gait(anim, base)
    return anim:IsCurrentAnimation(base) or playing_variant(anim, GAIT[base])
        or playing_variant(anim, CARRY[base])
        or (WEAPON_RUN[base] and playing_variant(anim, WEAPON_RUN[base]))
end

-- A hand swap need not restart a movement state. Only reconstruct a queue
-- that we know is the standard loop + soft stop. Never flush a mod's queue.
local function refresh_walk(inst, data)
    if data and data.eslot ~= EQUIPSLOTS.HANDS and data.eslot ~= EQUIPSLOTS.HEAD then return end
    local anim = inst.AnimState
    local st = tracked[anim]
    local walk = st and st.walk
    if not walk then return end
    local poses = walk_set(inst, walk.base)
    if poses == nil then return end
    local base, loop, stop = walk.base, walk.loop, walk.stop
    if stop and playing_gait(anim, stop) then
        base, loop = stop, false
    end
    if anim:IsCurrentAnimation(poses[base]) then return end
    if not playing_gait(anim, base) then return end

    local old_len = anim.GetCurrentAnimationLength and anim:GetCurrentAnimationLength() or 0
    local time = anim:GetCurrentAnimationTime()
    anim:PlayAnimation(base, loop)
    local new_len = anim.GetCurrentAnimationLength and anim:GetCurrentAnimationLength() or 0
    if old_len > 0 and new_len > 0 then
        local frac = loop and ((time % old_len) / old_len) or math.min(1, time / old_len)
        time = frac * new_len
    end
    anim:SetTime(time)
    if stop and base ~= stop then
        anim:PushAnimation(stop, false)
    end
end

local function is_idle_loop(anim)
    return playing_variant(anim, "idle_loop") or is_guard_loop(anim)
        or playing_variant(anim, CARRY_LOOP)
end

local idle_names = {}
for _, name in ipairs({ "idle_loop", GUARD_LOOP, CARRY_LOOP }) do
    idle_names[name] = name
    for _, clip in ipairs(bind_variants(name)) do idle_names[clip] = name end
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
    local suffix = inventory and hat_suffix(inventory) or ""
    if is_guard_weapon(item) then return GUARD_LOOP .. suffix end
    if item and not inventory:IsHeavyLifting() and not (inst.IsChannelCasting and inst:IsChannelCasting()) then
        return CARRY_LOOP .. suffix
    end
    return "idle_loop" .. suffix
end

-- Wilson starts a sanity pose with Play(pre) + Push(loop), or queues
-- both clips behind a recovery. Keep just one equipment-aware idle.
local MIND_IDLE = {
    idle_sanity_pre = "pre", idle_sanity_loop = "loop",
    idle_lunacy_pre = "pre", idle_lunacy_loop = "loop",
}

-- Server item_out starts AFTER the hand slot is filled. A ground pickup of
-- a scimitar queues its recovery before the inventory accepts the item, while
-- picking up other items while already holding a scimitar keeps the blade in
-- the right-hand guard and uses the free left hand.
local DRAW = {
    item_out = "wili_scimitar_item_out",
    pickup = "wili_scimitar_pickup",
    pickup_lag = "wili_scimitar_pickup_lag",
    pickup_pst = "wili_scimitar_pickup_pst",
}
local HOLD_PICKUP = {
    pickup = "wili_scimitar_hold_pickup",
    pickup_lag = "wili_scimitar_hold_pickup_lag",
    pickup_pst = "wili_scimitar_hold_pickup_pst",
}

local function draw_inventory(inst)
    if inst.prefab ~= "wili" or not (inst.sg and inst.sg.currentstate)
        or inst.AnimState:GetBankHash() ~= fitted or inst:HasTag("playerghost")
        or inst:HasTag("wereplayer") then
        return
    end
    local inv = inst.components.inventory or inst.replica.inventory
    local rider = inst.components.rider or inst.replica.rider
    if inv and not inv:IsHeavyLifting() and not (rider and rider:IsRiding())
        and not (inst.IsChannelCasting and inst:IsChannelCasting()) then
        return inv
    end
end

-- Wilson passes the removed item to item_in after clearing the hand slot.
-- Its first five frames use a private blade slot so an interrupt can never
-- clear a newly equipped item's swap_object.
local SHEATHE = "wili_scimitar_item_in"
local SHEATHE_BLADE = "wili_sheathe_blade"
local function can_sheathe(inst, item)
    if tracked[inst.AnimState] and is_guard_weapon(item) and item:IsValid() and item.GetWiliBladeBuild then
        local inv = draw_inventory(inst)
        return inv and not inv:GetEquippedItem(EQUIPSLOTS.HANDS)
    end
end

local function set_blade(anim, item)
    if item then
        local build, symbol, light = item:GetWiliBladeBuild()
        anim:OverrideSymbol(SHEATHE_BLADE, build, symbol)
        anim:SetSymbolLightOverride(SHEATHE_BLADE, light)
    else
        anim:ClearOverrideSymbol(SHEATHE_BLADE)
        anim:SetSymbolLightOverride(SHEATHE_BLADE, 0)
    end
end

-- An instant right click clears the hand before the queued SG event.
-- Bridge that interval only after a successful unequip from guard/draw.
local function prime_sheathe(inst, data)
    local act = data and data.action
    if not (act and act.action == ACTIONS.UNEQUIP and act.AddSuccessAction and is_guard_weapon(act.invobject)) then return end
    local anim, sg, item = inst.AnimState, inst.sg, act.invobject
    if not (sg and sg:HasStateTag("idle") and (is_guard_loop(anim) or anim:IsCurrentAnimation(DRAW.item_out))) then
        return
    end
    local mem = sg.statemem
    act:AddSuccessAction(function()
        if sg.statemem ~= mem or not can_sheathe(inst, item) then return end
        local st = tracked[anim]
        st.primed_blade = item
        set_blade(anim, item)
        anim:PlayAnimation(SHEATHE, false)
        -- An interrupt can prevent the queued event reaching item_in.
        inst:DoTaskInTime(FRAMES, function()
            if st.primed_blade == item then
                st.primed_blade = nil
                set_blade(anim, nil)
                if sg.statemem == mem and anim:IsCurrentAnimation(SHEATHE) then
                    anim:PlayAnimation("idle_loop", true)
                end
            end
        end)
    end)
end

local function install_sheathe(state)
    if not (state and state.onenter) then return end
    local enter, leave = state.onenter, state.onexit
    state.onenter = function(inst, item, ...)
        if can_sheathe(inst, item) then
            local anim = inst.AnimState
            local st = tracked[anim]
            inst.sg.statemem.wili_sheathe = true
            if st.primed_blade ~= item then set_blade(anim, item) end
            st.primed_blade = nil
        end
        return enter(inst, item, ...)
    end
    state.onexit = function(inst, ...)
        if inst.sg.statemem.wili_sheathe then set_blade(inst.AnimState, nil) end
        if leave then return leave(inst, ...) end
    end
end

-- Ordinary weapon attacks finish in Wilson's upright pose inside the attack
-- itself. Use a matching recovery only for Wili's on-foot held attacks.
-- Keep the original names available to actions like casting and pickup.
local HELD_ATTACK = {
    atk = "wili_carry_atk",
    whip = "wili_carry_whip",
    spearjab = "wili_carry_spearjab",
    lancejab = "wili_carry_lancejab",
    pocketwatch_atk = "wili_carry_pocketwatch_atk",
    attack_book = "wili_carry_attack_book",
    toolpunch = "wili_carry_toolpunch",
    punch = "wili_carry_punch",
    atk_recoil = "wili_carry_atk_recoil",
}

local function held_attack(inst, clip)
    local replacement = HELD_ATTACK[clip]
    if not replacement then return clip end
    local state = inst.sg and inst.sg.currentstate
    local expected = clip == "atk_recoil" and "attack_recoil" or "attack"
    if not state or state.name ~= expected then return clip end
    local inv = draw_inventory(inst)
    local hand = inv and inv:GetEquippedItem(EQUIPSLOTS.HANDS)
    -- Nightsword particles and the ranged King Cane gem flash check "atk".
    -- This bank uses identical frames for atk and wili_carry_atk.
    if clip == "atk" and hand and (hand.prefab == "nightsword"
        or (hand.prefab == "king_cane" and hand:HasTag("rangedweapon"))) then
        return clip
    end
    if hand and not is_guard_weapon(hand) and not (hand.HasTag and hand:HasTag("wili_scimitar")) then
        return replacement
    end
    return clip
end

-- Compare actual slots, not tags or the item supplied by an event.
local function same_item(a, b)
    return a == b or (a ~= nil and b ~= nil and a.GUID ~= nil and a.GUID == b.GUID)
end

local function drawing(draw, hand)
    if not is_guard_weapon(hand) then return false end
    if not draw.target then return true end
    -- The scene entity may already be gone when an inventory proxy arrives.
    -- On the predicting client only, an initially empty slot now containing
    -- the requested prefab is also sufficient. Never infer this from intent.
    return hand.prefab == draw.prefab and (hand == draw.target
        or (draw.guid ~= nil and draw.guid == hand.GUID) or draw.empty_preview)
end

local function start_draw(st, clip)
    local prior = st.draw
    st.draw = nil
    if not DRAW[clip] then return clip end
    local inst = st.owner
    local inv = draw_inventory(inst)
    if not inv then return clip end
    local sg = inst.sg
    local hand = inv:GetEquippedItem(EQUIPSLOTS.HANDS)
    if sg.currentstate.name == "item_out" and clip == "item_out" and is_guard_weapon(hand) then
        st.draw = { base = clip, mem = sg.statemem, map = DRAW }
        return DRAW[clip]
    elseif sg.currentstate.name == "doshortaction" then
        if clip == "pickup" then
            if is_guard_weapon(hand) then
                st.draw = { base = clip, mem = sg.statemem, map = HOLD_PICKUP }
                return HOLD_PICKUP[clip]
            end
            local act = inst.bufferedaction
            if act and ACTIONS and ACTIONS.PICKUP and act.action == ACTIONS.PICKUP and is_guard_weapon(act.target)
                and not same_item(hand, act.target) then
                -- Record intent only. A failed pickup or a pickup into inventory
                -- must show the same empty/occupied hand as the native action.
                st.draw = { base = clip, mem = sg.statemem, map = DRAW, target = act.target,
                    guid = act.target.GUID, prefab = act.target.prefab,
                    empty_preview = not inst.components.inventory and not hand }
            end
        elseif clip == "pickup_pst" and prior and prior.mem == sg.statemem
            and (prior.target or prior.map == HOLD_PICKUP) then
            -- Prediction can replace pickup_lag with an explicit recovery.
            prior.base, prior.nextclip = clip, nil
            st.draw = prior
            local map = prior.map or DRAW
            if drawing(st.draw, hand) then return map[clip] end
        end
    end
    return clip
end

local function queue_draw(st, clip, loop)
    local d, sg = st.draw, st.owner.sg
    if not d then return clip end
    local map = d.map or DRAW
    if (d.target or map == HOLD_PICKUP) and sg and sg.currentstate and not d.idle then
        if d.mem == sg.statemem and d.base == "pickup" and not d.nextclip
            and (clip == "pickup_lag" or clip == "pickup_pst") and loop == false then
            d.nextclip = clip
            if st.owner.AnimState:IsCurrentAnimation(map.pickup) then return map[clip] end
            return clip
        elseif sg.currentstate.name == "idle" and idle_names[clip]
            and sg.statemem.wili_queued_idle == clip then
            d.idle, d.loop, d.mem = true, loop, sg.statemem
            return clip
        end
    end
    st.draw = nil -- foreign queue: never replay or truncate it
    return clip
end

-- Rebind immediately at the original subframe, including a late replicated
-- hand change while the recovery and idle are already queued. Use the raw
-- methods so a rebind does not start another pickup or cancel the SG queue.
local function refresh_draw(inst, data)
    if data and data.eslot ~= EQUIPSLOTS.HANDS then return end
    local anim = inst.AnimState
    local st = tracked[anim]
    local d = st and st.draw
    if not d then return end
    local inv = draw_inventory(inst)
    if not inv or inst.sg.statemem ~= d.mem then
        st.draw = nil
        return
    end
    local map = d.map or DRAW
    local base = d.base
    if d.nextclip and (anim:IsCurrentAnimation(d.nextclip) or anim:IsCurrentAnimation(map[d.nextclip])) then
        base = d.nextclip
    elseif not (anim:IsCurrentAnimation(base) or anim:IsCurrentAnimation(map[base])) then
        st.draw = nil
        return
    end
    local held = drawing(d, inv:GetEquippedItem(EQUIPSLOTS.HANDS))
    if d.primed and not held then
        -- A withdrawn client preview must also discard its queued guard.
        st.draw = nil
        anim:PlayAnimation("idle_loop", true)
        return
    end
    local clip = held and map[base] or base
    if anim:IsCurrentAnimation(clip) then return end
    local raw = hooked_classes[get_anim_class(anim)]
    local timed = anim.GetCurrentAnimationTime and anim.SetTime
    local time = timed and anim:GetCurrentAnimationTime() or anim:GetCurrentAnimationFrame()
    raw.play(anim, clip, false)
    if timed then anim:SetTime(time) else anim:SetFrame(time) end
    if d.nextclip and base == d.base then
        raw.push(anim, held and map[d.nextclip] or d.nextclip, false)
    end
    if d.idle then
        local idle = idle_loop(inst)
        d.mem.wili_queued_idle = idle
        if d.loop == nil then raw.push(anim, idle) else raw.push(anim, idle, d.loop) end
    end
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
    if (data and data.eslot ~= EQUIPSLOTS.HANDS and data.eslot ~= EQUIPSLOTS.HEAD) or not (inst.sg and inst.sg.statemem.wili_idle_loop) then
        return
    end
    local anim, mem = inst.AnimState, inst.sg.statemem
    local clip = idle_loop(inst)
    if not clip then return end
    if is_idle_loop(anim) then
        mem.wili_queued_idle = nil
        if not anim:IsCurrentAnimation(clip) then
            -- A hand equip updates ARM_carry before Wilson processes the
            -- queued item_out event. Neither idle is safe in between: both
            -- already contain swap_object, while the draw starts empty.
            if idle_names[clip] == GUARD_LOOP and data and is_guard_weapon(data.item)
                and not data.no_animation and not data.item.projectileowner then
                local st = tracked[anim]
                local inv = st and draw_inventory(inst)
                if inv and not inv.isloading and same_item(inv:GetEquippedItem(EQUIPSLOTS.HANDS), data.item) then
                    -- Only prime an ordinary idle. Never rewind an incoming
                    -- server draw. Wilson takes over on item_out; a client
                    -- without that state can finish into guard on its own.
                    anim:PlayAnimation(DRAW.item_out, false)
                    anim:PushAnimation(clip, true)
                    st.draw = { base = "item_out", mem = mem, map = DRAW, primed = true }
                    return
                end
            end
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

    hooked_classes[cls] = { play = orig_PlayAnimation, push = orig_PushAnimation }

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
            if MIND_IDLE[clip] and sg and sg.currentstate and sg.currentstate.name == "idle" then
                return self:PlayAnimation("idle_loop", true)
            end
            -- The same sanity fidget is used during Charlie's arena teleport.
            -- Only skip the random idle, letting the SG restore the saved frame.
            if (clip == "idle_inaction_sanity" or clip == "idle_inaction_lunacy")
                and sg and sg.currentstate and sg.currentstate.name == "funnyidle" then
                sg.statemem.wili_skip_fidget = true
                return
            end
            if sg and sg.statemem then sg.statemem.wili_queued_idle = nil end
            if clip == "item_in" and sg and sg.statemem and sg.statemem.wili_sheathe then
                if self:IsCurrentAnimation(SHEATHE) then return end
                clip = SHEATHE
            end
            clip = held_attack(st.owner, clip)
            if clip == "idle_loop" then clip = idle_loop(st.owner) or clip end
            sync_bank_for_clip(self, st, clip, true)
            if st.draw or DRAW[clip] then
                local primed = st.draw and st.draw.primed
                clip = start_draw(st, clip)
                if primed and clip == DRAW.item_out and self:IsCurrentAnimation(clip)
                    and self.GetCurrentAnimationTime and self.SetTime then
                    -- Drop the provisional queue when the actual state takes
                    -- over, preserving the draw clock even on a late event.
                    local t = self:GetCurrentAnimationTime()
                    local result = orig_PlayAnimation(self, clip, ...)
                    if t > 0 then self:SetTime(t) end
                    return result
                end
            end
            local previous = st.walk
            st.walk = nil
            if GAIT[clip] then
                local poses = walk_set(st.owner, clip)
                if poses ~= nil then
                    -- Wilson re-enters run on every timeout and tests the
                    -- native name. Preserve an already looping custom clip.
                    if clip == "run_loop" and (...) == true and previous
                        and previous.base == clip and previous.loop and not previous.stop
                        and self:IsCurrentAnimation(poses[clip]) then
                        st.walk = previous
                        return
                    end
                    st.walk = { base = clip, loop = (...) }
                    clip = poses[clip]
                end
            end
        end
        return orig_PlayAnimation(self, clip, ...)
    end

    if orig_SetPercent ~= nil then
        cls.SetPercent = function(self, clip, ...)
            local st = tracked[self]
            if st ~= nil then
                st.walk, st.draw = nil, nil
                sync_bank_for_clip(self, st, clip, true)
            end
            return orig_SetPercent(self, clip, ...)
        end
    end

    if orig_PushAnimation ~= nil then
        cls.PushAnimation = function(self, clip, ...)
            local st = tracked[self]
            if st ~= nil then
                local sg = st.owner.sg
                if MIND_IDLE[clip] and sg and sg.currentstate and sg.currentstate.name == "idle" then
                    if MIND_IDLE[clip] == "pre" or sg.statemem.wili_idle_loop then return end
                    return self:PushAnimation("idle_loop", true)
                end
                clip = held_attack(st.owner, clip)
                if clip == "idle_loop" then
                    local chosen = idle_loop(st.owner)
                    if chosen then
                        clip = chosen
                        st.owner.sg.statemem.wili_queued_idle = chosen
                    end
                end
                local can_restore = orig_AnimDone ~= nil and orig_AnimDone(self)
                sync_bank_for_clip(self, st, clip, can_restore)
                if st.draw then clip = queue_draw(st, clip, (...)) end
                local walk = st.walk
                if walk then
                    local poses = walk_set(st.owner, walk.base)
                    if poses ~= nil and not walk.stop and STOP[walk.base]
                        and clip == STOP[walk.base] and (...) == false then
                        walk.stop = clip
                        clip = poses[clip]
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
            st.walk, st.draw = nil, nil
            st.fallback = false
        end
        return orig_SetBank(self, bank, ...)
    end

    if orig_SetBankAndPlayAnimation ~= nil then
        cls.SetBankAndPlayAnimation = function(self, bank, clip, ...)
            local st = tracked[self]
            if st ~= nil then
                st.walk, st.draw = nil, nil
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
        inst:ListenForEvent("equip", refresh_draw)
        inst:ListenForEvent("unequip", refresh_draw)
        inst:ListenForEvent("refreshinventory", refresh_draw)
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
    inst:ListenForEvent("performaction", prime_sheathe)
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

local function preserve_scimitar_run_footstep(state)
    if state == nil or state.ontimeout == nil or state.timeline == nil then
        return
    end
    local second_step
    for _, ev in ipairs(state.timeline) do
        if ev.time ~= nil and math.abs(ev.time - 15 * FRAMES) < 0.001 then
            second_step = ev.fn
            break
        end
    end
    if second_step == nil then
        return
    end
    local orig_ontimeout = state.ontimeout
    state.ontimeout = function(inst, ...)
        if inst.prefab == "wili"
            and playing_variant(inst.AnimState, GAIT.run_loop)
            and inst.sg ~= nil and inst.sg.timeinstate < 15 * FRAMES then
            second_step(inst)
        end
        return orig_ontimeout(inst, ...)
    end
end

local function install(sg)
    for _, name in ipairs({"sit_jumpon", "sitting", "stop_sitting", "sit_jumpoff"}) do
        restore_on_exit(sg.states[name])
    end
    restore_chair_animation(sg.states.sit_jumpoff, "sit_jump_off")
    restore_chair_animation(sg.states.stop_sitting_pst, "sit_off_pst")
    preserve_scimitar_run_footstep(sg.states.run)
    install_sheathe(sg.states.item_in)
end

local function is_player_bank(bank)
    return bank == native or bank == fitted
end

return {
    GUARD_LOOP = GUARD_LOOP,
    is_guard_weapon = is_guard_weapon,
    is_guard_loop = is_guard_loop,
    is_idle_loop = is_idle_loop,
    common_init = common_init,
    master_init = master_init,
    install = install,
    is_player_bank = is_player_bank,
    has_fitted_clip = has_fitted_clip,
}
