Assets = {Asset("ANIM", "anim/wili_scimitar_attack.zip"), Asset("ANIM", "anim/wili_body_fit.zip"),
          Asset("ANIM", "anim/wili_blade_drive.zip"),
          Asset("ANIM", "anim/wili_blade_newmoon.zip"),
          Asset("IMAGE", "images/saveslot_portraits/wili.tex"), Asset("ATLAS", "images/saveslot_portraits/wili.xml"),

          Asset("IMAGE", "images/selectscreen_portraits/wili.tex"),
          Asset("ATLAS", "images/selectscreen_portraits/wili.xml"),

          Asset("IMAGE", "images/selectscreen_portraits/wili_silho.tex"),
          Asset("ATLAS", "images/selectscreen_portraits/wili_silho.xml"), Asset("IMAGE", "bigportraits/wili.tex"),
          Asset("ATLAS", "bigportraits/wili.xml"), Asset("IMAGE", "images/map_icons/wili.tex"),
          Asset("ATLAS", "images/map_icons/wili.xml"), Asset("IMAGE", "images/avatars/avatar_wili.tex"),
          Asset("ATLAS", "images/avatars/avatar_wili.xml"), Asset("IMAGE", "images/avatars/avatar_ghost_wili.tex"),
          Asset("ATLAS", "images/avatars/avatar_ghost_wili.xml"),

          Asset("IMAGE", "images/avatars/self_inspect_wili.tex"),
          Asset("ATLAS", "images/avatars/self_inspect_wili.xml"), Asset("IMAGE", "images/inventoryimages/scimitar.tex"),
          Asset("ATLAS", "images/inventoryimages/scimitar.xml"),
          Asset("IMAGE", "images/inventoryimages/scimitar_upgraded.tex"),
          Asset("ATLAS", "images/inventoryimages/scimitar_upgraded.xml"),
          Asset("IMAGE", "images/names_wili.tex"),
          Asset("ATLAS", "images/names_wili.xml"),
          Asset("IMAGE", "images/names_gold_wili.tex"),
          Asset("ATLAS", "images/names_gold_wili.xml"),
          Asset("IMAGE", "images/names_gold_cn_wili.tex"),
          Asset("ATLAS", "images/names_gold_cn_wili.xml"),
}

TUNING.CHARACTER_PREFAB_MODCONFIGDATA = {}
TUNING.CHARACTER_PREFAB_MODCONFIGDATA["oneshotRate"] = GetModConfigData("oneshot_rate")
TUNING.CHARACTER_PREFAB_MODCONFIGDATA["gemGenRate"] = GetModConfigData("gem_gen_rate")
local unlock_tech_tree = GetModConfigData("unlock_tech_tree")
if unlock_tech_tree == nil then
    unlock_tech_tree = true
end
TUNING.CHARACTER_PREFAB_MODCONFIGDATA["unlockTechTree"] = unlock_tech_tree

AddMinimapAtlas("images/map_icons/wili.xml")
local register_inv_atlas = RegisterInventoryItemAtlas or GLOBAL.RegisterInventoryItemAtlas
if register_inv_atlas ~= nil then
    register_inv_atlas(GLOBAL.resolvefilepath("images/inventoryimages/scimitar.xml"), "scimitar.tex")
    register_inv_atlas(GLOBAL.resolvefilepath("images/inventoryimages/scimitar_upgraded.xml"), "scimitar_upgraded.tex")
end

local BodyFit = require "wili_body_fit"
local function GetHand(inst)
    local inventory = inst.components.inventory or inst.replica.inventory
    return inventory and inventory:GetEquippedItem(GLOBAL.EQUIPSLOTS.HANDS)
end

-- Change Wili's attack speed on both the server and the predicting client.
local extra_speed_mult = 1.5
-- One authored sample per simulation tick. Source pose F10 lands on tick 8
-- and a held attack may chain on tick 10 without speeding up the art.
local SCIMITAR_ATTACK_SPEED = 1
local SCIMITAR_ATTACK_PERIOD = 10 * GLOBAL.FRAMES
AddPrefabPostInit("wili", function(inst)
    local original_period
    local needs_restore = false

    local function CancelAttackTask(player)
        if player.remove_sgtag_task ~= nil then
            player.remove_sgtag_task:Cancel()
            player.remove_sgtag_task = nil
        end
    end

    local function RestoreAttackSpeed(player)
        if not needs_restore then
            return
        end
        needs_restore = false
        player.AnimState:SetDeltaTimeMultiplier(1)
        local combat = player.components.combat or player.replica and player.replica.combat
        if combat ~= nil and original_period ~= nil then
            combat.min_attack_period = original_period
        end
    end

    -- Scheduled callbacks run before the controller polls held attack. The
    -- SG timeout runs afterwards, so relying on it alone can cost one tick.
    -- Never perform the buffered action here. Native tick 8 owns the hit.
    local function OpenScimitarChain(player, sg, mem)
        if player.sg ~= sg or sg.statemem ~= mem then return end
        player.remove_sgtag_task = nil
        if sg:HasStateTag("attack") and not sg:HasStateTag("abouttoattack") then
            sg:RemoveStateTag("attack")
            sg:AddStateTag("idle")
        end
    end

    local function FinishAttack(player, sg, statemem)
        player.remove_sgtag_task = nil
        if player.sg ~= sg or sg.statemem ~= statemem then
            return
        end
        sg:RemoveStateTag("attack")
        sg:AddStateTag("idle")
        if GLOBAL.TheWorld.ismastersim then
            player:PerformBufferedAction()
        end
        -- The buffered action can enter another state, including a new attack.
        if player:IsValid() and player.sg == sg and sg.statemem == statemem then
            sg:RemoveStateTag("abouttoattack")
        end
    end

    inst:ListenForEvent("newstate", function(player, data)
        local sg = player.sg
        local statename = data and data.statename
        -- The native onenter can redirect a cooldown-blocked or special attack
        -- to another state. Ignore its stale outer event after the inner state
        -- has taken over.
        if statename == "attack" and sg and sg.currentstate ~= nil and sg.currentstate.name ~= statename then
            return
        end
        CancelAttackTask(player)
        RestoreAttackSpeed(player)
        if sg == nil or not (statename == "attack" or
            sg:HasStateTag("attack") and sg:HasStateTag("abouttoattack")) then
            return
        end

        local combat = player.components.combat or player.replica and player.replica.combat
        if combat == nil then
            return
        end
        if statename == "attack" and sg.statemem.wili_scimitar_melee then
            -- The server replicates min_attack_period. The predicting client
            -- only needs the same animation speed and native SG timeout.
            if player.components.combat ~= nil then
                original_period = combat.min_attack_period
                -- Combat uses a strict comparison on a network float. Match
                -- the native SG epsilon so cooldown cannot outlast tick 10.
                combat.min_attack_period = SCIMITAR_ATTACK_PERIOD - 0.0001
            end
            player.AnimState:SetDeltaTimeMultiplier(SCIMITAR_ATTACK_SPEED)
            sg:SetTimeout(SCIMITAR_ATTACK_PERIOD)
            player.remove_sgtag_task = player:DoTaskInTime(SCIMITAR_ATTACK_PERIOD,
                OpenScimitarChain, sg, sg.statemem)
            needs_restore = true
            return
        end
        local timeout = sg.timeout or 0.5 -- 防止某些模组没写timeout
        original_period = original_period or combat.min_attack_period or TUNING.WILSON_ATTACK_PERIOD
        local newperiod = timeout / extra_speed_mult
        combat.min_attack_period = newperiod
        player.AnimState:SetDeltaTimeMultiplier(math.min(2.5, extra_speed_mult))
        needs_restore = true
        player.remove_sgtag_task = player:DoTaskInTime(newperiod, FinishAttack, sg, sg.statemem)
    end)
    inst:ListenForEvent("onremove", function(player)
        CancelAttackTask(player)
        needs_restore = false
    end)
end)

-- Only Wili's two scimitars use the thrust and spin combo.
-- Only replace the ordinary on-foot melee pair after the SG selected it.
local WiliSilence = require "wili_silence"
AddStategraphPostInit("wilson", BodyFit.install)
AddStategraphPostInit("wilson_client", BodyFit.install)
AddStategraphPostInit("wilson", WiliSilence.install_stategraph)
AddStategraphPostInit("wilson_client", WiliSilence.install_client_stategraph)
AddStategraphPostInit("wilsonghost", WiliSilence.install_stategraph)
AddComponentPostInit("playeractionpicker", WiliSilence.install_action_picker)
local function UseScimitarAttack(sg)
    local state = sg.states.attack
    local old_onenter = state.onenter
    state.onenter = function(inst, ...)
        -- Sample the visible pose before the native state starts atk_pre.
        local from_guard = inst.prefab == "wili" and inst.sg.laststate == sg.states.idle
            and BodyFit.is_guard_loop(inst.AnimState)
        -- Read the outgoing pose before Wilson replaces it with atk_pre.
        -- Late clicks use the original recovery, never jump back to a cut.
        local anim = inst.AnimState
        local fast_thrust, fast_sweep = false, false
        if inst.prefab == "wili" and inst.sg.laststate == state then
            if anim:IsCurrentAnimation("wili_scimitar_guard_atk") then
                fast_thrust = anim:GetCurrentAnimationFrame() <= 6
            elseif anim:IsCurrentAnimation("wili_scimitar_spin_atk") then
                fast_sweep = anim:GetCurrentAnimationFrame() <= 6
            end
        end
        old_onenter(inst, ...)
        if inst.prefab ~= "wili" or inst.sg.currentstate ~= state
            or not BodyFit.is_player_bank(inst.AnimState:GetBankHash())
            or not inst.AnimState:IsCurrentAnimation("atk_pre") then
            return
        end

        local hand = GetHand(inst)
        local rider = inst.components.rider or inst.replica.rider
        if not hand or (rider and rider:IsRiding()) then return end

        if BodyFit.is_guard_weapon(hand) then
            if inst.sg.statemem.isbeaver or (hand.projectiledelay or 0) > 0
                or hand:HasTag("rangedweapon") or hand:HasTag("projectile") then
                return
            end
            inst.sg.statemem.wili_scimitar_melee = true
            -- Both stategraphs mark a direct attack-to-attack transition as
            -- chained. The previous swing gains "idle" at tick 10. Its local
            -- thrust tag lasts only one state, so a spin or interruption resets it.
            local thrust_tag = "wili_thrust_" .. hand.prefab
            local prev = inst.sg.lasttags
            if inst.sg.statemem.chained and prev and prev.idle and prev[thrust_tag] then
                inst.sg.statemem.wili_sweep_weapon = hand
                inst.AnimState:PlayAnimation(fast_thrust and "wili_scimitar_spin_link_atk_pre"
                    or "wili_scimitar_spin_atk_pre")
                inst.AnimState:PushAnimation("wili_scimitar_spin_atk", false)
            else
                inst.sg:AddStateTag(thrust_tag)
                local link = fast_sweep and inst.sg.statemem.chained and prev and prev.idle
                inst.AnimState:PlayAnimation(from_guard and "wili_scimitar_guard_atk_pre"
                    or link and "wili_scimitar_chain_link_atk_pre" or "wili_scimitar_chain_atk_pre")
                inst.AnimState:PushAnimation("wili_scimitar_guard_atk", false)
            end
        elseif hand.HasTag ~= nil and hand:HasTag("wili_scimitar") then
            -- Keep the existing clips and timing for tagged third-party weapons.
            inst.AnimState:PlayAnimation("wili_scimitar_atk_pre")
            inst.AnimState:PushAnimation("wili_scimitar_atk", false)
        end
    end
end

AddStategraphPostInit("wilson", UseScimitarAttack)
AddStategraphPostInit("wilson_client", UseScimitarAttack)

-- Keep Wili's current stance through scratching, kicking and sanity fidgets.
-- Wilson still selects hunger, temperature, grogginess and royalty reactions.
AddStategraphPostInit("wilson", function(sg)
    local state = sg.states.funnyidle
    if state == nil then return end
    local old_onenter = state.onenter
    state.onenter = function(inst, ...)
        local frame = inst.prefab == "wili" and BodyFit.is_idle_loop(inst.AnimState)
            and inst.AnimState:GetCurrentAnimationFrame() or nil
        old_onenter(inst, ...)
        if inst.prefab == "wili" and inst.sg.currentstate == state
            and (inst.sg.statemem.wili_skip_fidget or inst.AnimState:IsCurrentAnimation("idle_inaction")) then
            inst.sg:GoToState("idle")
            if frame ~= nil and BodyFit.is_idle_loop(inst.AnimState) then
                inst.AnimState:SetFrame(frame)
            end
        end
    end
end)

-- Suppress combat reactions in the server stategraph, not the damage/events
-- themselves, so health loss and Wili's revenge proc still work normally.
local function IsLivingWili(inst)
    return inst.prefab == "wili" and not inst:HasTag("playerghost") and
               inst.components.health ~= nil and not inst.components.health:IsDead()
end

local function PlayWiliHurtSound(inst, data)
    -- Keep only the physical hit impact; Wili remains silent with no vocal hurt cry.
    if not data.noimpactsound then
        inst.SoundEmitter:PlaySound("dontstarve/wilson/hit")
    end
end

AddStategraphPostInit("wilson", function(sg)
    local attacked = sg.events.attacked
    if attacked ~= nil then
        local old_attacked = attacked.fn
        attacked.fn = function(inst, data)
            data = data or {}
            -- Preserve waking, successful parries and special status effects.
            if not IsLivingWili(inst) or
                inst.sg:HasAnyStateTag("sleeping", "drowning", "falling", "devoured", "suspended") or
                (inst.sg:HasStateTag("parrying") and data.redirected) or data.stimuli == "electric" then
                return old_attacked(inst, data)
            end
            PlayWiliHurtSound(inst, data)
        end
    end

    for _, event in ipairs({"knockback", "repelled"}) do
        local handler = sg.events[event]
        if handler ~= nil then
            local old_handler = handler.fn
            handler.fn = function(inst, data)
                -- Spit-out uses knockback to move the player clear of the captor;
                -- blocking it can leave them trapped or immediately captured again.
                if not IsLivingWili(inst) or inst.sg:HasAnyStateTag("devoured", "suspended") then
                    return old_handler(inst, data)
                end
            end
        end
    end
end)

-- prevent making friends
AddPrefabPostInit("pigman", function(inst)
    if GLOBAL.TheWorld.ismastersim and inst.components.trader ~= nil then
        local oldPigOnGetItemFromPlayer = inst.components.trader.onaccept
        inst.components.trader.onaccept = function(inst, giver, item)
            if giver == nil or giver.prefab ~= "wili" then
                if oldPigOnGetItemFromPlayer ~= nil then
                    oldPigOnGetItemFromPlayer(inst, giver, item)
                end
            else
                if item.components.edible ~= nil then
                    -- meat makes us friends (unless I'm a guard)
                    if (item.components.edible.foodtype == GLOBAL.FOODTYPE.MEAT or item.components.edible.foodtype ==
                        GLOBAL.FOODTYPE.HORRIBLE) and item.components.inventoryitem ~= nil and
                        ( -- make sure it didn't drop due to pockets full
                        item.components.inventoryitem:GetGrandOwner() == inst or
                            -- could be merged into a stack
                            (not item:IsValid() and inst.components.inventory:FindItem(function(obj)
                                return obj.prefab == item.prefab and obj.components.stackable ~= nil and
                                           obj.components.stackable:IsStack()
                            end) ~= nil)) then
                        if inst.components.combat:TargetIs(giver) then
                            inst.components.combat:SetTarget(nil)
                        elseif giver.components.leader ~= nil and
                            not (inst:HasTag("guard") or giver:HasTag("monster") or giver:HasTag("merm")) then

                            if giver.components.minigame_participator == nil then
                                giver:PushEvent("makefriend")
                                -- giver.components.leader:AddFollower(inst)
                            end
                            -- inst.components.follower:AddLoyaltyTime(item.components.edible:GetHunger() * TUNING.PIG_LOYALTY_PER_HUNGER)
                            -- inst.components.follower.maxfollowtime =
                            --     giver:HasTag("polite")
                            --     and TUNING.PIG_LOYALTY_MAXTIME + TUNING.PIG_LOYALTY_POLITENESS_MAXTIME_BONUS
                            --     or TUNING.PIG_LOYALTY_MAXTIME
                        end
                    end
                    if inst.components.sleeper:IsAsleep() then
                        inst.components.sleeper:WakeUp()
                    end
                end
                if item.components.equippable ~= nil and item.components.equippable.equipslot == GLOBAL.EQUIPSLOTS.HEAD then
                    local current = inst.components.inventory:GetEquippedItem(GLOBAL.EQUIPSLOTS.HEAD)
                    if current ~= nil then
                        inst.components.inventory:DropItem(current)
                    end
                    inst.components.inventory:Equip(item)
                    inst.AnimState:Show("hat")
                end
            end
        end

    end
end)

AddPrefabPostInit("bunnyman", function(inst)
    if GLOBAL.TheWorld.ismastersim and inst.components.trader ~= nil then
        local oldBunnyOnGetItemFromPlayer = inst.components.trader.onaccept
        inst.components.trader.onaccept = function(inst, giver, item)
            if giver == nil or giver.prefab ~= "wili" then
                if oldBunnyOnGetItemFromPlayer ~= nil then
                    oldBunnyOnGetItemFromPlayer(inst, giver, item)
                end
            else
                if item.components.edible ~= nil then
                    if (item.prefab == "carrot" or item.prefab == "carrot_cooked") and item.components.inventoryitem ~=
                        nil and ( -- make sure it didn't drop due to pockets full
                    item.components.inventoryitem:GetGrandOwner() == inst or
                        -- could be merged into a stack
                        (not item:IsValid() and inst.components.inventory:FindItem(function(obj)
                            return obj.prefab == item.prefab and obj.components.stackable ~= nil and
                                       obj.components.stackable:IsStack()
                        end) ~= nil)) then
                        if inst.components.combat:TargetIs(giver) then
                            inst.components.combat:SetTarget(nil)
                        elseif giver.components.leader ~= nil then
                            if giver.components.minigame_participator == nil then
                                giver:PushEvent("makefriend")
                                -- giver.components.leader:AddFollower(inst)
                            end
                            -- inst.components.follower:AddLoyaltyTime(
                            --     giver:HasTag("polite")
                            --     and TUNING.RABBIT_CARROT_LOYALTY + TUNING.RABBIT_POLITENESS_LOYALTY_BONUS
                            --     or TUNING.RABBIT_CARROT_LOYALTY
                            -- )
                        end
                    end
                    if inst.components.sleeper:IsAsleep() then
                        inst.components.sleeper:WakeUp()
                    end
                end

                -- I wear hats
                if item.components.equippable ~= nil and item.components.equippable.equipslot == GLOBAL.EQUIPSLOTS.HEAD then
                    local current = inst.components.inventory:GetEquippedItem(GLOBAL.EQUIPSLOTS.HEAD)
                    if current ~= nil then
                        inst.components.inventory:DropItem(current)
                    end
                    inst.components.inventory:Equip(item)
                    inst.AnimState:Show("hat")
                end
            end
        end
    end

end)

AddPrefabPostInit("rocky", function(inst)
    if GLOBAL.TheWorld.ismastersim and inst.components.trader ~= nil then
        local oldRockyOnGetItemFromPlayer = inst.components.trader.onaccept
        inst.components.trader.onaccept = function(inst, giver, item)
            if giver == nil or giver.prefab ~= "wili" then
                if oldRockyOnGetItemFromPlayer ~= nil then
                    oldRockyOnGetItemFromPlayer(inst, giver, item)
                end
            else
                if item.components.edible ~= nil and item.components.edible.foodtype == GLOBAL.FOODTYPE.ELEMENTAL and
                    item.components.inventoryitem ~= nil and ( -- make sure it didn't drop due to pockets full
                item.components.inventoryitem:GetGrandOwner() == inst or
                    -- could be merged into a stack
                    (not item:IsValid() and inst.components.inventory:FindItem(function(obj)
                        return obj.prefab == item.prefab and obj.components.stackable ~= nil and
                                   obj.components.stackable:IsStack()
                    end) ~= nil)) then
                    if inst.components.combat:TargetIs(giver) then
                        inst.components.combat:SetTarget(nil)
                    elseif giver.components.leader ~= nil then
                        if not giver.components.minigame_participator then
                            giver:PushEvent("makefriend")
                            -- giver.components.leader:AddFollower(inst)
                        end
                        -- inst.components.follower:AddLoyaltyTime(
                        --     (giver:HasTag("polite") and TUNING.ROCKY_LOYALTY + TUNING.ROCKY_POLITENESS_LOYALTY_BONUS) or
                        --         TUNING.ROCKY_LOYALTY)
                        inst.sg:GoToState("rocklick")
                    end
                end

                if inst.components.sleeper:IsAsleep() then
                    inst.components.sleeper:WakeUp()
                end
            end
        end
    end

end)

-- Suppress only the native flower-picking sanity gain for Wili while keeping
-- rose thorns, plantkilled events, and any other flower hooks intact.
local function PreventWiliFlowerSanity(inst)
    if not GLOBAL.TheWorld.ismastersim or inst.components.pickable == nil then
        return
    end
    local old_onpicked = inst.components.pickable.onpickedfn
    if old_onpicked == nil then
        return
    end
    inst.components.pickable.onpickedfn = function(flower, picker, ...)
        if picker == nil or picker.prefab ~= "wili" or picker.components.sanity == nil then
            return old_onpicked(flower, picker, ...)
        end
        local sanity = picker.components.sanity
        local old_dodelta = sanity.DoDelta
        local had_override = GLOBAL.rawget(sanity, "DoDelta")
        local blocked = false
        sanity.DoDelta = function(self, delta, ...)
            if not blocked and delta == TUNING.SANITY_TINY then
                blocked = true
                return
            end
            return old_dodelta(self, delta, ...)
        end
        local ok, err = GLOBAL.pcall(old_onpicked, flower, picker, ...)
        sanity.DoDelta = had_override
        if not ok then
            GLOBAL.error(err, 0)
        end
    end
end

AddPrefabPostInit("flower", PreventWiliFlowerSanity)
AddPrefabPostInit("flower_rose", PreventWiliFlowerSanity)

-- Hide equipment by symbol. Wilson's body layers also contain hands,
-- weapons and the head in some clips. Keep these hooks in the entry
-- script so existing Workshop installs need no additional module.
do
    local function refresh_head(inst, data)
        if data and data.eslot and data.eslot ~= GLOBAL.EQUIPSLOTS.HEAD then return end
        local inv = inst.components.inventory
        local hat = inv and inv:GetEquippedItem(GLOBAL.EQUIPSLOTS.HEAD)
        local armored = hat and (hat.components.armor or hat:HasTag("armor"))
        local fullhelm = hat and hat:HasTag("fullhelm_hat")
        local anim = inst.AnimState

        -- Equipping or removing a hat clears headbase_hat between flame
        -- frames. A few bare-head clips also draw that symbol on HEAD.
        -- Leave non-armour full-face cosmetics (e.g. pumpkinhat) alone.
        if fullhelm and not armored then return end
        if inst._wili_flame_active then
            local build, source = anim:GetSymbolOverride("headbase")
            if build and source then anim:OverrideSymbol("headbase_hat", build, source) end
        elseif fullhelm then
            anim:ClearOverrideSymbol("headbase_hat")
        end
        if not armored then return end

        -- Use the game's bare-head layers without invoking the item's unequip
        -- callback. This leaves its protection, durability and set bonus intact.
        anim:Hide("HAT")
        anim:Hide("HAIR_HAT")
        anim:Show("HAIR_NOHAT")
        anim:Show("HAIR")
        anim:Show("HEAD")
        anim:Hide("HEAD_HAT")
        anim:Hide("HEAD_HAT_NOHELM")
        anim:Hide("HEAD_HAT_HELM")
        if fullhelm then
            anim:UseHeadHatExchange(false)
            anim:ShowSymbol("face")
            anim:ShowSymbol("swap_face")
            anim:ShowSymbol("beard")
            anim:ShowSymbol("cheeks")
        end
    end

    local function update_shell(inst)
        -- During the hide action the shell replaces most of the character.
        if inst._wili_tall_pack or (inst.sg and inst.sg:HasStateTag("shell")) then
            inst.AnimState:ShowSymbol("swap_body_tall")
        else
            inst.AnimState:HideSymbol("swap_body_tall")
        end
    end

    local function worn_pack(inv)
        -- Slot extensions can move a backpack out of the body slot.
        for _, item in pairs(inv.equipslots) do
            if item:HasTag("backpack") then return item end
        end
    end

    -- With extra slots, equipping or removing armour/amulets can overwrite
    -- the pack's symbols. Repair only lost bindings, without re-equipping
    -- the container or restarting skin effects.
    local pack_builds = {
        backpack = "swap_backpack", piggyback = "swap_piggyback",
        krampus_sack = "swap_krampus_sack", icepack = "swap_icepack",
        spicepack = "swap_chefpack", seedpouch = "seedpouch", candybag = "candybag",
    }

    local function matches(value, name)
        return value == name or (type(value) == "number" and type(name) == "string" and value == GLOBAL.hash(name))
    end

    local function restore_symbol(anim, pack, symbol, build, skin, source)
        source = source or symbol
        local current, part = anim:GetSymbolOverride(symbol)
        if matches(current, skin or build) and matches(part, source) then return end
        if skin then
            anim:OverrideItemSkinSymbol(symbol, skin, source, pack.GUID, build)
        else
            anim:OverrideSymbol(symbol, build, source)
        end
    end

    local function refresh(inst, data)
        local inv = inst.components.inventory
        local heavy = inv and inv:IsHeavyLifting()
        local pack = inv and not heavy and worn_pack(inv)
        local build = pack and pack_builds[pack.prefab]
        local show_body = heavy or build
        local show_accessory = pack
        inst._wili_tall_pack = nil
        if build then
            local skin = pack.prefab ~= "candybag" and pack:GetSkinBuild()
            restore_symbol(inst.AnimState, pack, "swap_body", build, skin)
            if pack.prefab == "backpack" or pack.prefab == "piggyback" then
                -- These only bind swap_body. A separate vest can own backpack.
                show_accessory = not inst.AnimState:GetSymbolOverride("backpack")
            else
                restore_symbol(inst.AnimState, pack, "backpack", build, skin)
            end
        elseif pack then
            -- More Equip Slots binds a modded pack to the tall symbol, with
            -- the armour, clothing or amulet on the ordinary body symbol.
            local anim = inst.AnimState
            if inv:GetEquippedItem(GLOBAL.EQUIPSLOTS.BODY) == pack and anim:GetSymbolOverride("swap_body_tall") then
                inst._wili_tall_pack = true
            else
                -- Without that renderer only trust a binding recorded on
                -- this pack's own equip event, before other slots can replace it.
                if data and data.item == pack then
                    local atlas, part = anim:GetSymbolOverride("swap_body")
                    local changed = atlas ~= inst._wili_hidden_build or part ~= inst._wili_hidden_part
                    inst._wili_pack_symbol = changed and atlas and part and { guid = pack.GUID, build = atlas, source = part }
                end
                local saved = inst._wili_pack_symbol
                if saved and saved.guid == pack.GUID then
                    restore_symbol(anim, pack, "swap_body", saved.build, nil, saved.source)
                    show_body = true
                end
            end
        elseif not heavy then
            inst._wili_pack_symbol = nil
            -- A pack with no body art of its own can leave the old armour binding intact.
            inst._wili_hidden_build, inst._wili_hidden_part = inst.AnimState:GetSymbolOverride("swap_body")
        end
        if show_body then
            inst.AnimState:ShowSymbol("swap_body")
        else
            inst.AnimState:HideSymbol("swap_body")
        end
        if show_accessory then
            inst.AnimState:ShowSymbol("backpack")
        else
            inst.AnimState:HideSymbol("backpack")
        end
        update_shell(inst)
        refresh_head(inst, data)
    end

    local function on_state(inst)
        local sg = inst.sg
        if sg and (sg:HasStateTag("shell") or (sg.lasttags and sg.lasttags.shell)) then
            update_shell(inst)
        end
    end

    AddPrefabPostInit("wili", function(inst)
        -- Match both puffed cheeks to the mask, preserving the ink and alpha.
        -- Tint the symbol only. Some eating clips also put eyes on its layer.
        if inst.AnimState.SetSymbolMultColour then
            inst.AnimState:SetSymbolMultColour("cheeks", 50 / 253, 52 / 241, 54 / 232, 1)
        end

        -- The authoritative AnimState replicates these flags to all observers.
        if not GLOBAL.TheWorld.ismastersim then return end
        inst:ListenForEvent("equip", refresh)
        inst:ListenForEvent("unequip", refresh)
        inst:ListenForEvent("refreshinventory", refresh)
        inst:ListenForEvent("ms_respawnedfromghost", refresh)
        inst:ListenForEvent("newstate", on_state)
        refresh(inst)
    end)

    -- These armour prefabs create local follower sprites on each rendering
    -- machine. Leave the network entity, colour sync and gameplay effects alone.
    local function hide_armor_fx(inst)
        if GLOBAL.TheNet:IsDedicated() then return end
        local method = GLOBAL.TheWorld.ismastersim and "AttachToOwner" or "OnEntityReplicated"
        local attach = inst[method]
        if not attach then return end
        inst[method] = function(self, ...)
            attach(self, ...)
            local owner = self.entity:GetParent()
            if owner and owner.prefab == "wili" and self.fx then
                for _, part in ipairs(self.fx) do
                    part:Hide()
                end
            end
        end
    end

    for _, name in ipairs({ "armor_voidcloth_fx", "armorwagpunk_fx",
        "armor_lunarplant_glow_fx", "armor_lunarplant_husk_glow_fx",
        "lunarplanthat_fx", "voidclothhat_fx", "wagpunkhat_fx" }) do
        AddPrefabPostInit(name, hide_armor_fx)
    end
end

local Solitary = require "wili_solitary"
AddPrefabPostInit("wili", Solitary.install)
AddPrefabPostInit("polly_rogershat", Solitary.hat)
AddPrefabPostInit("salty_doghat", Solitary.hat)
AddPrefabPostInit("cursed_monkey_token", Solitary.token)

local PRD = require "wili_prd"
local invincibility_rate = GetModConfigData("invincibility_rate")
if invincibility_rate == nil then
    invincibility_rate = 0.13
end

local WiliRevenge = require "wili_revenge"
local REVENGE_PANIC_RADIUS = 6
local REVENGE_PANIC_SECONDS = 3
local PANIC_MUST = { "_health" }
local PANIC_EXCLUDE = {
    "INLIMBO", "epic", "player", "playerghost", "companion", "player_aligned",
    "domesticated", "structure", "wall", "FX",
}

-- Use the creature's own panic behaviour. Epic scares can break follower loyalty.
local function CanPanicWildlife(inst, target)
    if target == inst or not target:IsValid() or not target.entity:IsVisible() then
        return false
    end
    local c = target.components
    if not (c.hauntable and c.hauntable.panicable and c.health) or c.health:IsDead() then
        return false
    end
    -- IsAlly alone does not protect another player's followers in PvP.
    local leader = c.follower and c.follower:GetLeader()
    if leader and leader:HasTag("player") then return false end
    if c.rideable and c.rideable:IsBeingRidden() then return false end
    return not inst.components.combat:IsAlly(target)
end

local function PanicNearbyWildlife(inst)
    local x, y, z = inst.Transform:GetWorldPosition()
    local nearby = GLOBAL.TheSim:FindEntities(x, y, z, REVENGE_PANIC_RADIUS, PANIC_MUST, PANIC_EXCLUDE)
    for _, target in ipairs(nearby) do
        if CanPanicWildlife(inst, target) then
            local c = target.components
            c.hauntable:Panic(REVENGE_PANIC_SECONDS)
            if c.sleeper and c.sleeper:IsAsleep() then
                c.sleeper:WakeUp()
            end
            if target:IsValid() and target.brain then
                target.brain:ForceUpdate()
            end
        end
    end
end

local function CancelRevengeTask(inst)
    WiliRevenge.stop(inst)
    if inst._wili_revenge_task ~= nil then
        inst._wili_revenge_task:Cancel()
        inst._wili_revenge_task = nil
    end
end

local function onAttacked(inst, data)
    if not IsLivingWili(inst) or inst._wili_revenge_task ~= nil or inst.components.health:IsInvincible() then
        return
    end
    if PRD.roll(inst, "revenge", invincibility_rate) then
        inst.components.health:SetInvincible(true)
        inst._wili_revenge_task = inst:DoTaskInTime(13, function()
            inst._wili_revenge_task = nil
            if IsLivingWili(inst) then
                inst.components.health:SetInvincible(false)
            end
            WiliRevenge.stop(inst)
        end)
        WiliRevenge.start(inst)
        PanicNearbyWildlife(inst)
    end
end

local function onDamageImmunity(inst)
    if not GLOBAL.TheWorld.ismastersim then
        return
    end

    if inst.components.combat ~= nil then
        inst:ListenForEvent("attacked", onAttacked)
    end
    inst:ListenForEvent("death", CancelRevengeTask)
    inst:ListenForEvent("ms_becameghost", CancelRevengeTask)
    inst:ListenForEvent("onremove", CancelRevengeTask)

    local inventory = inst.components.inventory
    if inventory ~= nil then
        local old_applydamage = inventory.ApplyDamage
        inventory.ApplyDamage = function(self, damage, attacker, weapon, spdamage)
            -- Combat normally wears equipment before checking health invincibility.
            -- Bypass only incoming equipment damage; offensive uses still wear weapons.
            if IsLivingWili(self.inst) and self.inst.components.health:IsInvincible() then
                return damage, spdamage
            end
            return old_applydamage(self, damage, attacker, weapon, spdamage)
        end
    end
end

AddPrefabPostInit("wili", onDamageImmunity)

local require = GLOBAL.require
local STRINGS = GLOBAL.STRINGS
local ScimitarUpgrade = require "wili_scimitar_upgrade"

-- Track intact max-level Shadow Mauls and ensure the scimitar upgrade recipe
-- always consumes a max-level maul even if lower-level mauls sit earlier in inventory.
AddPrefabPostInit("shadow_battleaxe", function(inst)
    if not GLOBAL.TheWorld.ismastersim then
        return
    end
    local old_setlevel = inst.SetLevel
    if old_setlevel ~= nil then
        inst.SetLevel = function(axe, level, loading, ...)
            local ret = old_setlevel(axe, level, loading, ...)
            ScimitarUpgrade.SyncShadowBattleaxeTag(axe)
            return ret
        end
    end
    ScimitarUpgrade.SyncShadowBattleaxeTag(inst)
end)

AddComponentPostInit("builder", function(self)
    local old_get_ingredients = self.GetIngredients
    if old_get_ingredients ~= nil then
        self.GetIngredients = function(builder, recname, ...)
            local ingredients, discounted = old_get_ingredients(builder, recname, ...)
            ingredients = ScimitarUpgrade.PatchIngredients(builder, recname, ingredients)
            return ingredients, discounted
        end
    end
end)

-- Preserve Wili's innate water-walking when Frosted Fin Cap (iceskaterhat) or
-- Elf Cap (iceskater_wfhat) stops skating, depletes, or is unequipped:
-- IceSkater:SetEnabled(false) re-adds COLLISION.LIMITS and IceSkater:Stop()
-- resets drownable.enabled = true and triggers CheckDrownable().
AddComponentPostInit("iceskater", function(self, inst)
    local target = inst or self.inst
    if target == nil or target.prefab ~= "wili" then
        return
    end

    local function keep_waterwalk(comp)
        local owner = comp.inst
        if owner == nil or not owner:IsValid() then
            return
        end
        if owner.RestoreWiliCollision ~= nil then
            owner:RestoreWiliCollision()
        else
            if owner.components ~= nil and owner.components.drownable ~= nil then
                owner.components.drownable.enabled = false
            end
            if not owner:HasTag("sitting_on_chair") and owner.Physics ~= nil
                and owner.Physics:GetCollisionMask() ~= GLOBAL.COLLISION.GROUND then
                owner.Physics:SetCollisionMask(GLOBAL.COLLISION.GROUND)
            end
            local bit_lib = GLOBAL.bit
            if owner.sg ~= nil and owner.sg.statemem ~= nil and owner.sg.statemem.collisionmask ~= nil
                and bit_lib ~= nil and GLOBAL.COLLISION ~= nil and GLOBAL.COLLISION.LIMITS ~= nil then
                owner.sg.statemem.collisionmask = bit_lib.band(
                    owner.sg.statemem.collisionmask,
                    bit_lib.bnot(GLOBAL.COLLISION.LIMITS)
                )
            end
        end
    end

    local old_set_enabled = self.SetEnabled
    if old_set_enabled ~= nil then
        self.SetEnabled = function(comp, enable, ...)
            local ret = old_set_enabled(comp, enable, ...)
            if not enable then
                keep_waterwalk(comp)
            end
            return ret
        end
    end

    local old_stop = self.Stop
    if old_stop ~= nil then
        self.Stop = function(comp, ...)
            local ret = old_stop(comp, ...)
            keep_waterwalk(comp)
            return ret
        end
    end
end)

-- Optimize Wili's pathfinding on both server and predicting clients (including
-- ghost joins where ConfigureGhostLocomotor skips ExtraConfigurePlayerLocomotor).
AddComponentPostInit("locomotor", function(self, inst)
    local target = inst or self.inst
    if target == nil or target.prefab ~= "wili" then
        return
    end
    if target.ExtraConfigurePlayerLocomotor ~= nil then
        target:ExtraConfigurePlayerLocomotor()
    end
end)

-- player_common assigns inst.OnSleepIn / inst.OnWakeUp after master_postinit,
-- so wrap them here to suspend Wili's moonvision while sleeping (tent, bedroll,
-- knockout) and restore it on wake — allowing Winter's Feast trees to drop gifts.
AddPrefabPostInit("wili", function(inst)
    if not GLOBAL.TheWorld.ismastersim then
        return
    end
    local old_onsleepin = inst.OnSleepIn
    if old_onsleepin ~= nil then
        inst.OnSleepIn = function(player, ...)
            if player.SetWiliSleeping ~= nil then
                player:SetWiliSleeping(true)
            end
            return old_onsleepin(player, ...)
        end
    end
    local old_onwakeup = inst.OnWakeUp
    if old_onwakeup ~= nil then
        inst.OnWakeUp = function(player, ...)
            if player.SetWiliSleeping ~= nil then
                player:SetWiliSleeping(false)
            end
            return old_onwakeup(player, ...)
        end
    end
end)

local language = GLOBAL.LOC.GetLocaleCode()
local function LocalizedText(english, simplified, traditional)
    return language == "zht" and traditional or
               (language == "zh" or language == "zhr") and simplified or english
end

STRINGS.CHARACTERS.WILI = require "speech_wili"
STRINGS.NAMES.SCIMITAR = LocalizedText("Silver Moon Scimitar", "银月弯刀", "銀月彎刀")
STRINGS.RECIPE_DESC.SCIMITAR = LocalizedText("Forbidden Twins", "禁忌的雙生", "禁忌的雙生")
STRINGS.CHARACTERS.GENERIC.DESCRIBE.SCIMITAR = STRINGS.CHARACTERS.WILI.DESCRIBE.SCIMITAR
STRINGS.NAMES.SCIMITAR_UPGRADED = LocalizedText("Awakened Silver Moon Scimitar", "银月弯刀·觉醒", "銀月彎刀·覺醒")
STRINGS.RECIPE_DESC.SCIMITAR_UPGRADED = LocalizedText(
    "+30 planar DMG, 10 lifesteal\n1.1x DMG vs Shadow & Lunar",
    "+30位面伤害,10吸血\n1.1倍暗影与月亮阵营伤害",
    "+30位面傷害,10吸血\n1.1倍暗影與月亮陣營傷害"
)
STRINGS.CHARACTERS.GENERIC.DESCRIBE.SCIMITAR_UPGRADED = STRINGS.CHARACTERS.WILI.DESCRIBE.SCIMITAR_UPGRADED
STRINGS.CHARACTERS.GENERIC.ACTIONFAIL = STRINGS.CHARACTERS.GENERIC.ACTIONFAIL or {}
STRINGS.CHARACTERS.GENERIC.ACTIONFAIL.BUILD = STRINGS.CHARACTERS.GENERIC.ACTIONFAIL.BUILD or {}
STRINGS.CHARACTERS.GENERIC.ACTIONFAIL.BUILD.WILI_NEED_MAX_SHADOW_BATTLEAXE =
    STRINGS.CHARACTERS.WILI.ACTIONFAIL.BUILD.WILI_NEED_MAX_SHADOW_BATTLEAXE

TUNING.GAMEMODE_STARTING_ITEMS.DEFAULT.WILI = {"scimitar", "lunar_forge_kit", "shadow_forge_kit"}
TUNING.STARTING_ITEM_IMAGE_OVERRIDE["scimitar"] = {
    atlas = "images/inventoryimages/scimitar.xml",
    image = "scimitar.tex"
}
PrefabFiles = {"wili", "wili_none", "scimitar", "wili_blink_trail", "wili_soul_release"}
--- 制作栏部分
local wilitab = AddRecipeTab("wili's Tab", 996, "images/modicon.xml", "modicon.tex", "wili_builder")
local scimitar_recipe = AddRecipe("scimitar", {Ingredient("nightmarefuel", 2), Ingredient("goldnugget", 2),
                                               Ingredient("walrus_tusk", 1)}, wilitab, GLOBAL.TECH.NONE, nil, nil, nil,
    nil, "wili_builder", "images/inventoryimages/scimitar.xml", "scimitar.tex")

local scimitar_upgraded_recipe = AddRecipe("scimitar_upgraded", {
    Ingredient("scimitar", 1, "images/inventoryimages/scimitar.xml"),
    Ingredient("sword_lunarplant", 1),
    Ingredient("shadow_battleaxe", 1, nil, nil, "shadow_battleaxe_l4.tex"),
    Ingredient("purebrilliance", 10),
    Ingredient("horrorfuel", 10),
    Ingredient("opalpreciousgem", 10),
}, wilitab, GLOBAL.TECH.NONE, {
    canbuild = ScimitarUpgrade.CanBuild,
    no_deconstruction = true,
}, nil, nil, nil, "wili_builder", "images/inventoryimages/scimitar_upgraded.xml", "scimitar_upgraded.tex")

local livinglog_recipe = AddRecipe("livinglog", {Ingredient("nightmarefuel", 1), Ingredient("log", 1)}, wilitab,
    GLOBAL.TECH.NONE, nil, nil, nil, 1, "wili_builder")

local shadow_forge_kit_recipe = AddRecipe("shadow_forge_kit", {Ingredient("nightmarefuel", 5),
                                                               Ingredient("dreadstone", 2), Ingredient("horrorfuel", 1)},
    wilitab, GLOBAL.TECH.NONE, nil, nil, nil, 1, "wili_builder")

local lunar_forge_kit_recipe = AddRecipe("lunar_forge_kit", {Ingredient("moonrocknugget", 5),
                                                             Ingredient("moonglass", 5), Ingredient("purebrilliance", 1)},
    wilitab, GLOBAL.TECH.NONE, nil, nil, nil, 1, "wili_builder")

local horrorfuel_recipe = AddRecipe("horrorfuel", {Ingredient("nightmarefuel", 3)}, wilitab, GLOBAL.TECH.NONE, nil, nil,
    nil, 2, "wili_builder")

local voidcloth_recipe = AddRecipe("voidcloth",
    {Ingredient("horrorfuel", 1), Ingredient("silk", 1), Ingredient("redgem", 1)}, wilitab, GLOBAL.TECH.NONE, nil, nil,
    nil, 3, "wili_builder")

local dreadstone_recipe = AddRecipe("dreadstone", {Ingredient("horrorfuel", 1), Ingredient("rocks", 1)}, wilitab,
    GLOBAL.TECH.NONE, nil, nil, nil, 3, "wili_builder")

local moonrocknugget_recipe = AddRecipe("moonrocknugget", {Ingredient("rocks", 2)}, wilitab, GLOBAL.TECH.NONE, nil, nil,
    nil, 3, "wili_builder")

local moonglass_recipe = AddRecipe("moonglass", {Ingredient("moonrocknugget", 1), Ingredient("bluegem", 1)}, wilitab,
    GLOBAL.TECH.NONE, nil, nil, nil, 3, "wili_builder")

local moonglass_charged_recipe = AddRecipe("moonglass_charged",
    {Ingredient("moonglass", 1), Ingredient("lightbulb", 1)}, wilitab, GLOBAL.TECH.NONE, nil, nil, nil, 3,
    "wili_builder")

local purebrilliance_recipe = AddRecipe("purebrilliance", {Ingredient("moonglass_charged", 3)}, wilitab,
    GLOBAL.TECH.NONE, nil, nil, nil, 3, "wili_builder")

local lunarplant_husk_recipe = AddRecipe("lunarplant_husk", {Ingredient("eggplant", 1), Ingredient("bluegem", 1)},
    wilitab, GLOBAL.TECH.NONE, nil, nil, nil, 3, "wili_builder")

local bluegem_recipe = AddRecipe("bluegem", {Ingredient("purplegem", 1)}, wilitab, GLOBAL.TECH.NONE, nil, nil, nil, 3,
    "wili_builder")

local redgem_recipe = AddRecipe("redgem", {Ingredient("purplegem", 1)}, wilitab, GLOBAL.TECH.NONE, nil, nil, nil, 3,
    "wili_builder")

local purplegem_recipe = AddRecipe("purplegem", {Ingredient("bluegem", 1), Ingredient("redgem", 1)}, wilitab,
    GLOBAL.TECH.NONE, nil, nil, nil, 3, "wili_builder")

local greengem_recipe = AddRecipe("greengem", {Ingredient("bluegem", 1), Ingredient("yellowgem", 1)}, wilitab,
    GLOBAL.TECH.NONE, nil, nil, nil, 3, "wili_builder")

local orangegem_recipe = AddRecipe("orangegem", {Ingredient("yellowgem", 1), Ingredient("redgem", 1)}, wilitab,
    GLOBAL.TECH.NONE, nil, nil, nil, 3, "wili_builder")

local yellowgem_recipe = AddRecipe("yellowgem", {Ingredient("opalpreciousgem", 1)}, wilitab, GLOBAL.TECH.NONE, nil, nil,
    nil, 5, "wili_builder")

local opalpreciousgem_recipe = AddRecipe("opalpreciousgem",
    {Ingredient("redgem", 1), Ingredient("bluegem", 1), Ingredient("purplegem", 1), Ingredient("greengem", 1),
     Ingredient("orangegem", 1), Ingredient("yellowgem", 1)}, wilitab, GLOBAL.TECH.NONE, nil, nil, nil, 1,
    "wili_builder")

local opalstaff_recipe = AddRecipe("opalstaff", {Ingredient("opalpreciousgem", 1), Ingredient("livinglog", 2),
                                                 Ingredient("nightmarefuel", 4)}, wilitab, GLOBAL.TECH.NONE, nil, nil,
    nil, 1, "wili_builder")
--- end of the character recipe tab

-- The character select screen lines
STRINGS.CHARACTER_TITLES.wili = LocalizedText("Moon Shadow Assassin", "月影刺客", "月影刺客")
STRINGS.CHARACTER_NAMES.wili = LocalizedText("Wili", "葳丽", "葳麗")
STRINGS.CHARACTER_DESCRIPTIONS.wili = LocalizedText(
    "*seeing thing clear at night\n*ice cold\n*deadly weapon",
    "*在黑夜中看清万物\n*冷若冰霜\n*拥有致命武器",
    "*在黑夜中看清萬物\n*冷若冰霜\n*擁有致命武器")
STRINGS.CHARACTER_QUOTES.wili = LocalizedText('"kill every last one of them"', '"一个不留。"', '"一個不留。"')
STRINGS.CHARACTER_SURVIVABILITY.wili = LocalizedText("Slim", "较低", "較低")

-- The character's name as appears in-game 
STRINGS.NAMES.WILI = STRINGS.CHARACTER_NAMES.wili
STRINGS.SKIN_NAMES.wili_none = STRINGS.CHARACTER_NAMES.wili

-- The skins shown in the cycle view window on the character select screen.
-- A good place to see what you can put in here is in skinutils.lua, in the function GetSkinModes
local skin_modes = {{
    type = "ghost_skin",
    anim_bank = "ghost",
    idle_anim = "idle",
    scale = 0.75,
    offset = {0, -25}
}}

-- Add mod character to mod character list. Also specify a gender. Possible genders are MALE, FEMALE, ROBOT, NEUTRAL, and PLURAL.
AddModCharacter("wili", "FEMALE", skin_modes)

-- CharacterButton uses Wilson's idle_loop_ui pivot, well below the face.
-- Compensate for the larger scale so the head stays centred as it moves.
if GLOBAL.CHARACTER_BUTTON_SCALE and GLOBAL.CHARACTER_BUTTON_OFFSET then
    GLOBAL.CHARACTER_BUTTON_SCALE.wili = .33
    GLOBAL.CHARACTER_BUTTON_OFFSET.wili = -57
end

-- LoadoutSelect prepends the shared default skin mode to every mod character.
-- Select Wili's in-world poses before the puppet starts its first idle frame.
if not GLOBAL.TheNet:IsDedicated() then
    local preview_bank = "wili_body_fit"

    local function fitted_emote(emote)
        if type(emote) ~= "table" then
            return emote ~= nil and BodyFit.has_fitted_clip(emote)
        end
        -- A queued sequence must be playable in a single bank.
        for _, clip in ipairs(emote) do
            if not BodyFit.has_fitted_clip(clip) then return false end
        end
        return #emote > 0
    end

    AddClassPostConstruct("widgets/skinspuppet", function(puppet)
        local set_skins = puppet.SetSkins
        puppet.SetSkins = function(self, prefab, base, clothes, skip, mode, ...)
            if prefab == "wili" then
                if mode == nil or mode == "normal_skin" or mode == "normalSkin" then
                    mode = GLOBAL.GetSkinModes(prefab)[1]
                end
                if type(mode) == "table" and (mode.type or "normal_skin") == "normal_skin"
                    and (mode.anim_bank or "wilson") == "wilson"
                    and BodyFit.has_fitted_clip(mode.idle_anim or "idle_loop") then
                    mode = GLOBAL.shallowcopy(mode)
                    mode.anim_bank = preview_bank
                end
            end
            return set_skins(self, prefab, base, clothes, skip, mode, ...)
        end

        -- SkinsPuppet:DoEmote hardcodes Wilson even when the idle bank is
        -- custom. Keep its queue and loop rules for fitted wardrobe gestures.
        local do_emote = puppet.DoEmote
        puppet.DoEmote = function(self, emote, loop, force, push, ...)
            if self.prefabname ~= "wili" or self.currentanimbank ~= preview_bank
                or not fitted_emote(emote) then
                return do_emote(self, emote, loop, force, push, ...)
            end
            local anim = self.animstate
            if self.sitting or not (force or anim:IsCurrentAnimation("idle_loop")) then return end
            anim:SetBank(preview_bank)
            if type(emote) == "table" then
                anim:PlayAnimation(emote[1])
                for i = 2, #emote do anim:PushAnimation(emote[i], loop) end
                self.looping = loop
            else
                if push then anim:PushAnimation(emote) else anim:PlayAnimation(emote) end
                self.looping = false
            end
        end
    end)
end
