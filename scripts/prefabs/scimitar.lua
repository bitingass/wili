local BlinkOnHit = require "wili_blink"
local ScimitarUpgrade = require "wili_scimitar_upgrade"

local BladeTrail = require "wili_blade_trail"
local TRAIL_BANK = "wili_blade_trail"
local BANK = "wili_eclipse_shiv"
local BANK_AWAKENED = "wili_eclipse_shiv_awakened"
local EDGE_FX = "wili_eclipse_shiv_edge_fx"
local EDGE_FX_AWAKENED = "wili_eclipse_shiv_awakened_edge_fx"
local HIT_FX = "wili_eclipse_hit_fx"
local UPGRADED_HIT_FLAG = 16

-- Mod asset registration resolves file paths in place. Give each prefab its own Asset.
local edge_assets = {Asset("ANIM", "anim/wili_eclipse_shiv.zip"), Asset("ANIM", "anim/wili_blade_trail.zip"), Asset("ANIM", "anim/wili_blade_dark.zip")}
local edge_awakened_assets = {Asset("ANIM", "anim/wili_eclipse_shiv_awakened.zip"), Asset("ANIM", "anim/wili_blade_trail.zip"), Asset("ANIM", "anim/wili_blade_dark.zip")}
local hit_assets = {Asset("ANIM", "anim/wili_blade_trail.zip")}
local assets = {
    Asset("ANIM", "anim/wili_eclipse_shiv.zip"),
    Asset("ANIM", "anim/scimitar.zip"),
    Asset("ANIM", "anim/swap_scimitar.zip"),
    Asset("ATLAS", "images/inventoryimages/scimitar.xml"),
    Asset("IMAGE", "images/inventoryimages/scimitar.tex"),
}
local awakened_assets = {
    Asset("ANIM", "anim/wili_eclipse_shiv_awakened.zip"),
    Asset("ANIM", "anim/scimitar.zip"),
    Asset("ANIM", "anim/swap_scimitar.zip"),
    Asset("ATLAS", "images/inventoryimages/scimitar_upgraded.xml"),
    Asset("IMAGE", "images/inventoryimages/scimitar_upgraded.tex"),
}

-- FollowSymbol uses an exclusive end frame, as on official voidcloth_scythe and sword_lunarplant.
local held_frames = {
    { clip = "held_a_", first = 0, stop = 3 },
    { clip = "held_b_", first = 5, stop = 8 },
}
local MOON_PHASES = {
    "new", "waxing_quarter", "waxing_half", "waxing_threequarter",
    "full", "waning_threequarter", "waning_half", "waning_quarter",
}
local MOON_PHASE_ID = {}
for i, phase in ipairs(MOON_PHASES) do
    MOON_PHASE_ID[phase] = i
end
local moonlight = {
    new = 0.12, waxing_quarter = 0.20, waxing_half = 0.30, waxing_threequarter = 0.38,
    full = 0.46, waning_threequarter = 0.34, waning_half = 0.24, waning_quarter = 0.16,
}
-- Native GPU Bloom moonlight edge intensity & alpha per moon phase (0 on New Moon; flowing richest on Full Moon)
local moon_edge_light = {
    new = 0.00, waxing_quarter = 0.50, waxing_half = 0.68, waxing_threequarter = 0.80,
    full = 0.92, waning_threequarter = 0.74, waning_half = 0.60, waning_quarter = 0.44,
}
local moon_edge_alpha = {
    new = 0.00, waxing_quarter = 0.36, waxing_half = 0.78, waxing_threequarter = 0.90,
    full = 1.00, waning_threequarter = 0.84, waning_half = 0.59, waning_quarter = 0.32,
}
-- Crisp 2.0x lossless dorsal shadow flame intensity per moon phase (richest on New Moon, sleek & alive on Full Moon)
local spine_flame_alpha = {
    new = 1.00, waxing_quarter = 0.96, waxing_half = 0.93, waxing_threequarter = 0.90,
    full = 0.86, waning_threequarter = 0.91, waning_half = 0.95, waning_quarter = 0.98,
}
-- Moon phase still modulates the small contact flecks.
local hit_light = {
    new = 0.30, waxing_quarter = 0.45, waxing_half = 0.62, waxing_threequarter = 0.75,
    full = 0.90, waning_threequarter = 0.65, waning_half = 0.50, waning_quarter = 0.35,
}

local function blade_light_for(phase, upgraded)
    local base = moonlight[phase] or 0.12
    return upgraded and math.min(0.64, base + 0.16) or base
end

local function moon_edge_light_for(phase, upgraded)
    local base = moon_edge_light[phase] or 0.00
    if base <= 0 then
        return 0
    end
    return upgraded and math.min(1.00, base + 0.10) or base
end

local function eye_glow_light_for(phase, upgraded)
    local base = moon_edge_light[phase] or 0.50
    if base < 0.50 then
        base = 0.50
    end
    return upgraded and math.min(1.00, base + 0.14) or base
end

local function apply_moon_edge_style(anim, symbol, phase, upgraded)
    if anim == nil then return end
    local light = moon_edge_light_for(phase, upgraded)
    local alpha = moon_edge_alpha[phase] or 0
    anim:SetSymbolLightOverride(symbol, light)
    if anim.SetSymbolMultColour ~= nil then
        anim:SetSymbolMultColour(symbol, 1, 1, 1, alpha)
    end
end

local function apply_spine_flame_style(anim, symbol, phase, upgraded)
    if anim == nil then return end
    local alpha = spine_flame_alpha[phase] or 0.95
    anim:SetSymbolLightOverride(symbol, upgraded and 0.16 or 0.08)
    if anim.SetSymbolMultColour ~= nil then
        anim:SetSymbolMultColour(symbol, 1, 1, 1, alpha)
    end
end

-- As in hitsparks_fx, anchor on the near surface of the struck model.
-- Resolve each victim separately before damage can remove it.
local function ContactPoint(owner, target)
    local tx, ty, tz = target.Transform:GetWorldPosition()
    local ox, _, oz = owner.Transform:GetWorldPosition()
    local dx, dz = tx - ox, tz - oz
    local facing = dx * dx + dz * dz > .000001 and math.atan2(-dz, dx) * RADIANS
        or owner.Transform:GetRotation()
    local angle = facing * DEGREES
    local radius = target:GetPhysicsRadius(.5)
    -- Vanilla hit_3 rises above its .5 anchor. The Wili flare is drawn
    -- around its pivot, so lift its core by about 105 art units (150/unit).
    local _, size, height = GetCombatFxSize(target)
    local lift = height == "high" and 1.1 or size == "tiny" and .32
        or size == "large" and 1.0 or .7
    return tx - math.cos(angle) * radius, ty + .5 + lift, tz + math.sin(angle) * radius, facing, radius
end

local function EmitContact(x, y, z, facing, phase, upgraded, scale)
    local fx = SpawnPrefab(HIT_FX)
    if fx == nil then
        return
    end
    fx:Setup(x, y, z, facing, phase, scale, upgraded)
end

local function spawn_hit_fx(inst, owner, data, sweep)
    if data == nil or data.weapon ~= inst or not (data.target and data.target:IsValid()) then return end
    local target = data.target
    local x, y, z, facing, radius = ContactPoint(owner, target)
    local scale = math.min(1.55, 0.92 + radius * 0.22)
    EmitContact(x, y, z, facing, inst._moon, inst._upgraded, sweep and scale * .80 or scale)
end

local EYE_GAZE_POSES = { "up", "down", "left", "right", "center" }

local function eye_light_for(phase, pose, upgraded)
    local base = blade_light_for(phase, upgraded)
    local glow = eye_glow_light_for(phase, upgraded)
    if pose == "closed" then
        return base
    elseif pose == "half_blink" then
        return (base + glow) * 0.5
    end
    return glow
end

local function bank_for(upgraded)
    return upgraded and BANK_AWAKENED or BANK
end

local function apply_eye_to_fx(fx, phase, pose, upgraded)
    if fx == nil or not fx:IsValid() then return end
    fx.AnimState:OverrideSymbol("shiv_eye", bank_for(upgraded), "shiv_eye_" .. phase .. "_" .. pose)
    fx.AnimState:SetSymbolLightOverride("shiv_eye", eye_light_for(phase, pose, upgraded))
end

local function apply_eye_pose(inst, pose)
    local phase = inst._moon or "new"
    pose = pose or inst._eye_gaze or "center"
    inst._eye_pose = pose
    inst.AnimState:OverrideSymbol("shiv_ground_eye", bank_for(inst._upgraded), "shiv_ground_eye_" .. phase .. "_" .. pose)
    inst.AnimState:SetSymbolLightOverride("shiv_ground_eye", eye_light_for(phase, pose, inst._upgraded))
    if inst._edges ~= nil then
        for _, fx in ipairs(inst._edges) do
            apply_eye_to_fx(fx, phase, pose, inst._upgraded)
        end
    end
end

local function cancel_eye_blink_steps(inst)
    if inst._eye_blink_steps ~= nil then
        for _, task in ipairs(inst._eye_blink_steps) do
            task:Cancel()
        end
        inst._eye_blink_steps = nil
    end
    inst._eye_blinking = false
end

local function stop_eye_ai(inst)
    cancel_eye_blink_steps(inst)
    if inst._eye_gaze_task ~= nil then
        inst._eye_gaze_task:Cancel()
        inst._eye_gaze_task = nil
    end
    if inst._eye_blink_task ~= nil then
        inst._eye_blink_task:Cancel()
        inst._eye_blink_task = nil
    end
end

local function pick_next_eye_gaze(current)
    -- Prefer active directional glances (up/down/left/right) and avoid repeating the same pose back-to-back.
    local choices = {}
    for _, p in ipairs(EYE_GAZE_POSES) do
        if p ~= current then
            table.insert(choices, p)
            if p ~= "center" then
                table.insert(choices, p)
            end
        end
    end
    return choices[math.random(#choices)] or "center"
end

local schedule_eye_gaze
local schedule_eye_blink

schedule_eye_gaze = function(inst)
    if inst._eye_gaze_task ~= nil then
        inst._eye_gaze_task:Cancel()
    end
    inst._eye_gaze_task = inst:DoTaskInTime(1.5 + math.random() * 2.1, function()
        inst._eye_gaze_task = nil
        if not inst:IsValid() then return end
        local next_gaze = pick_next_eye_gaze(inst._eye_gaze)
        inst._eye_gaze = next_gaze
        if not inst._eye_blinking then
            apply_eye_pose(inst, next_gaze)
        end
        schedule_eye_gaze(inst)
    end)
end

schedule_eye_blink = function(inst)
    if inst._eye_blink_task ~= nil then
        inst._eye_blink_task:Cancel()
    end
    -- Occasional unhurried blink every 5.5 - 11.0 seconds.
    inst._eye_blink_task = inst:DoTaskInTime(5.5 + math.random() * 5.5, function()
        inst._eye_blink_task = nil
        if not inst:IsValid() then return end
        cancel_eye_blink_steps(inst)
        inst._eye_blinking = true
        apply_eye_pose(inst, "half_blink")
        local steps = {}
        inst._eye_blink_steps = steps
        steps[1] = inst:DoTaskInTime(0.045, function()
            if not inst:IsValid() or not inst._eye_blinking then return end
            apply_eye_pose(inst, "closed")
        end)
        steps[2] = inst:DoTaskInTime(0.165, function()
            if not inst:IsValid() or not inst._eye_blinking then return end
            apply_eye_pose(inst, "half_blink")
        end)
        steps[3] = inst:DoTaskInTime(0.210, function()
            inst._eye_blink_steps = nil
            inst._eye_blinking = false
            if not inst:IsValid() then return end
            if math.random() < 0.5 then
                inst._eye_gaze = pick_next_eye_gaze(inst._eye_gaze)
            end
            apply_eye_pose(inst, inst._eye_gaze or "center")
            schedule_eye_blink(inst)
        end)
    end)
end

local function start_eye_ai(inst)
    if not inst:IsValid() then return end
    stop_eye_ai(inst)
    -- Only the Awakened Eclipse Shiv has living eye gaze movement & blinking;
    -- Base scimitar keeps a still, centered 8-phase moon eye.
    if not inst._upgraded then
        inst._eye_gaze = "center"
        apply_eye_pose(inst, "center")
        return
    end
    inst._eye_gaze = inst._eye_gaze or "center"
    apply_eye_pose(inst, inst._eye_gaze)
    schedule_eye_gaze(inst)
    schedule_eye_blink(inst)
end

local function play_edge(fx, slot, phase, eye_pose, upgraded)
    apply_moon_edge_style(fx.AnimState, "shiv_moon_edge", phase, upgraded)
    apply_spine_flame_style(fx.AnimState, "shiv_spine_flame", phase, upgraded)
    fx.AnimState:PlayAnimation(slot.clip .. phase, true)
    apply_eye_to_fx(fx, phase, eye_pose or "center", upgraded)
end

local function show_weapon(owner, phase, upgraded)
    -- The ring, wrapped grip, guard, blade and spine are one owner-drawn 2.0x lossless RGBA sprite.
    -- The two native FollowSymbol slots (matching official voidcloth_scythe / sword_lunarplant) carry
    -- lossless dorsal shadow flames, SetSymbolBloom moonlight edge, Shadow Atrium vein pulse, and living Phase Eye.
    owner.AnimState:OverrideSymbol("swap_object", bank_for(upgraded), "shiv_weapon_" .. phase)
    owner.AnimState:SetSymbolLightOverride("swap_object", blade_light_for(phase, upgraded))
end

local function update_moon(inst)
    local state = TheWorld.state
    local phase = state[inst._moon_key] or "new"
    if phase ~= "new" and phase ~= "full" then
        phase = (state[inst._wax_key] and "waxing_" or "waning_") .. phase
    end
    if not moonlight[phase] then phase = "new" end
    if inst._moon == phase then return end
    inst._moon = phase
    inst.AnimState:SetSymbolLightOverride("shiv_planted_" .. phase, blade_light_for(phase, inst._upgraded))
    apply_moon_edge_style(inst.AnimState, "shiv_ground_moon_edge", phase, inst._upgraded)
    apply_spine_flame_style(inst.AnimState, "shiv_ground_spine_flame", phase, inst._upgraded)
    inst.AnimState:PlayAnimation("ground_" .. phase, true)
    if inst._edge_owner ~= nil then
        show_weapon(inst._edge_owner, phase, inst._upgraded)
    end
    if inst._edges ~= nil then
        for i, fx in ipairs(inst._edges) do
            play_edge(fx, held_frames[i], phase, inst._eye_pose, inst._upgraded)
        end
    end
    apply_eye_pose(inst, inst._eye_pose or inst._eye_gaze or "center")
end

local function clear_followers(inst)
    local edges, owner = inst._edges, inst._edge_owner
    inst._edges = nil
    if edges ~= nil then
        for _, fx in ipairs(edges) do
            if fx:IsValid() then
                if owner ~= nil and owner:IsValid() and owner.components.colouradder ~= nil then
                    owner.components.colouradder:DetachChild(fx)
                end
                fx:Remove()
            end
        end
    end
end

local function remove_edges(inst)
    clear_followers(inst)
    local owner = inst._edge_owner
    if owner ~= nil then
        inst:RemoveEventCallback("onremove", inst._on_edge_owner_removed, owner)
        inst:RemoveEventCallback("onattackother", inst._on_owner_hit, owner)
        local inventory = owner:IsValid() and owner.components.inventory or nil
        local current = inventory ~= nil and inventory:GetEquippedItem(EQUIPSLOTS.HANDS) or nil
        if inventory ~= nil and (current == nil or current == inst) then
            owner.AnimState:ClearOverrideSymbol("swap_object")
            owner.AnimState:SetSymbolLightOverride("swap_object", 0)
        end
        inst._edge_owner = nil
    end
end

local function attach_edges(inst, owner)
    remove_edges(inst)
    local edges = {}
    inst._edges, inst._edge_owner = edges, owner
    inst:ListenForEvent("onremove", inst._on_edge_owner_removed, owner)
    -- This combat event follows the native hit-range test and precedes damage,
    -- destruction of the victim and Wili's existing weapon blink callback.
    inst:ListenForEvent("onattackother", inst._on_owner_hit, owner)
    show_weapon(owner, inst._moon, inst._upgraded)
    local edge_prefab = inst._upgraded and EDGE_FX_AWAKENED or EDGE_FX
    for i, slot in ipairs(held_frames) do
        local fx = SpawnPrefab(edge_prefab)
        if fx == nil then
            clear_followers(inst)
            return
        end
        edges[i] = fx
        fx.entity:SetParent(owner.entity)
        fx.Follower:FollowSymbol(owner.GUID, "swap_object", nil, nil, nil, true, nil, slot.first, slot.stop)
        fx.components.highlightchild:SetOwner(owner)
        if owner.components.colouradder ~= nil then
            owner.components.colouradder:AttachChild(fx)
        end
        play_edge(fx, slot, inst._moon, inst._eye_pose, inst._upgraded)
    end
end

local function onequip(inst, owner)
    if owner.prefab ~= "wili" then
        if owner.components.talker then
            owner.components.talker:Say(STRINGS.CHARACTERS.WILI.ANNOUNCE_WILI_REJECTED)
        end
        owner:DoTaskInTime(0, function()
            local inv = owner.components.inventory
            if inv ~= nil and inv:GetEquippedItem(EQUIPSLOTS.HANDS) == inst then
                inv:Unequip(EQUIPSLOTS.HANDS)
                inv:GiveItem(inst)
            end
        end)
        return
    end

    attach_edges(inst, owner)
    start_eye_ai(inst)
    owner.AnimState:Show("ARM_carry")
    owner.AnimState:Hide("ARM_normal")
end

local function onunequip(inst, owner)
    remove_edges(inst)
    stop_eye_ai(inst)
    owner.AnimState:Hide("ARM_carry")
    owner.AnimState:Show("ARM_normal")
end

local gem = {"redgem", "bluegem", "purplegem", "greengem", "orangegem", "yellowgem", "opalpreciousgem"}
-- local gem = {"opalpreciousgem"}
local function better_random_seed()
    local time_seed = tonumber(tostring(os.time()):reverse():sub(1, 6))
    local line_seed = tonumber(tostring(debug.getinfo(1).currentline):reverse())
    return time_seed + line_seed
end

math.randomseed(better_random_seed())

local gem_gen_rate = TUNING.CHARACTER_PREFAB_MODCONFIGDATA["gemGenRate"]
local GEM_DROP_CHANCE = 1 + (-1.0) * gem_gen_rate -- x%
local GEM_OFFSET_RADIUS = 2
local GEM_OFFSET_ATTEMPTS = 3
local GEM_DROP_SOUND = "aqol/new_test/gem"

-- Remember the confirmed spin and exclude the primary from secondary damage.
local SWEEP_RADIUS = 1.5
local SWEEP_MUST = { "_combat" }
local SWEEP_EXCLUDE = {
    "INLIMBO", "FX", "NOCLICK", "DECOR", "notarget", "noattack", "invisible",
    "flight", "stealth", "player", "playerghost", "companion", "player_aligned",
    "domesticated", "wall", "decoy", "balloon", "groundspike",
}

local function RecordSweep(inst, owner, data)
    local mem = owner.sg and owner.sg.statemem
    if not (inst._upgraded and TheWorld.ismastersim and owner.prefab == "wili" and mem
            and mem.wili_sweep_weapon == inst and mem.attacktarget == data.target
            and data.projectile == nil and data.target and data.target:IsValid()) then
        return
    end
    mem.wili_sweep_weapon = nil
    inst._sweep_hit = { owner = owner, primary = data.target, stimuli = data.stimuli }
    return true
end

-- Training bags are structures. The older target dummies are monsters
-- without hostility. Only these six practice targets bypass those filters.
local SWEEP_TRAINING_TARGETS = {
    punchingbag = true, punchingbag_lunar = true, punchingbag_shadow = true,
    dummytarget = true, dummytarget_lunar = true, dummytarget_shadow = true,
}

local function IsSweepEnemy(owner, combat, v)
    if not v:IsValid() or not v.components.combat or not v.components.health
        or v.components.health:IsDead() or not combat:CanTarget(v) or combat:IsAlly(v) then
        return false
    end
    local follower = v.components.follower
    local leader = follower and follower:GetLeader()
    if leader and leader:HasTag("player") then return false end
    if owner:TargetForceAttackOnly(v) or (v.HostileToPlayerTest and v:HasTag("shadowsubmissive")
        and not v:HostileToPlayerTest(owner)) then return false end
    if SWEEP_TRAINING_TARGETS[v.prefab] then return true end
    if v:HasTag("structure") then return false end
    if v.components.combat.target == owner then return true end
    if owner.HostileTest then return owner:HostileTest(v) end
    if v.HostileToPlayerTest then return v:HostileToPlayerTest(owner) end
    return v:HasTag("hostile")
end

local function SweepNearby(inst, owner, hit)
    local combat = owner.components.combat
    if not combat then return end
    -- Sample Wili's position after BlinkOnHit, even when the strike involved no movement.
    local cx, cy, cz = owner.Transform:GetWorldPosition()
    local enemies = TheSim:FindEntities(cx, cy, cz, SWEEP_RADIUS, SWEEP_MUST, SWEEP_EXCLUDE)
    local phase = inst._moon
    -- GetAttacked has no return value. Confirm each hit via the synchronous
    -- event, without repeating any part of the attack or its primary procs.
    local pending, confirmed
    local function OnSecondaryHit(_, data)
        if pending and data and data.target == pending and data.weapon == inst
            and not data.from_doattack and not data.redirected then
            confirmed = true
        end
    end
    owner:ListenForEvent("onhitother", OnSecondaryHit)
    for _, v in ipairs(enemies) do
        if not (inst:IsValid() and owner:IsValid()) then break end
        if v ~= hit.primary and v ~= owner and IsSweepEnemy(owner, combat, v) then
            -- Use the weapon's damage against this enemy, including planar
            -- damage and alignment. Cancel only Wili's primary kill roll.
            -- Never re-enter DoAttack, OnAttack, or the primary proc chain.
            local mult = combat.damagemultiplier == 99999 and 2 / 99999 or 1
            local damage, special = combat:CalcDamage(v, inst, mult)
            -- Save contact before damage can remove a defeated victim.
            local x, y, z, facing = ContactPoint(owner, v)
            pending, confirmed = v, false
            v.components.combat:GetAttacked(owner, damage, inst, hit.stimuli, special)
            pending = nil
            if confirmed then
                EmitContact(x, y, z, facing, phase, true, .54)
            end
        end
    end
    owner:RemoveEventCallback("onhitother", OnSecondaryHit)
end

local function TryDropGem(target)
    -- 宝石掉落逻辑
    if math.random() >= GEM_DROP_CHANCE then
        local gem_to_spawn = gem[math.random(#gem)]
        local pt = target:GetPosition()
        local st_pt = FindWalkableOffset(pt, math.random() * 2 * math.pi, GEM_OFFSET_RADIUS, GEM_OFFSET_ATTEMPTS)
        if st_pt then
            st_pt = st_pt + pt
            local st = SpawnPrefab(gem_to_spawn)
            if st ~= nil then
                st.Transform:SetPosition(st_pt.x, st_pt.y, st_pt.z)
                if st.SoundEmitter ~= nil then
                    st.SoundEmitter:PlaySound(PICKUPSOUNDS ~= nil and PICKUPSOUNDS[st.pickupsound or "gem"] or GEM_DROP_SOUND)
                end
            end
        end
    end
end

local function onattack(inst, owner, target)
    local hit = inst._sweep_hit
    if hit and hit.owner == owner and hit.primary == target then
        inst._sweep_hit = nil
    else
        hit = nil
    end
    local landed = BlinkOnHit(inst, owner, target)
    if landed then TryDropGem(target) end
    if hit and owner:IsValid() and inst:IsValid() then
        SweepNearby(inst, owner, hit)
    end
end

local function on_upgraded_prebuilt(inst, builder)
    if builder == nil or not builder:IsValid() then return end
    if builder.SoundEmitter ~= nil then
        builder.SoundEmitter:PlaySound("rifts4/nightmare_axe/levelup")
    end
    if builder.Transform ~= nil and SpawnPrefab ~= nil then
        local x, y, z = builder.Transform:GetWorldPosition()
        for _, fxname in ipairs({ "shadow_puff_large_front", "moonpulse_fx" }) do
            local fx = SpawnPrefab(fxname)
            if fx ~= nil and fx.Transform ~= nil then
                fx.Transform:SetPosition(x, y, z)
            end
        end
    end
end

local function make_scimitar(upgraded)
    local inst = CreateEntity()
    inst.entity:AddTransform()
    inst.entity:AddAnimState()
    inst.entity:AddSoundEmitter()
    inst.entity:AddNetwork()
    MakeInventoryPhysics(inst)

    local bank = bank_for(upgraded)
    inst.AnimState:SetBank(bank)
    inst.AnimState:SetBuild(bank)
    inst.AnimState:PlayAnimation("ground_new", true)
    if inst.AnimState.SetSymbolBloom ~= nil then
        inst.AnimState:SetSymbolBloom("shiv_ground_moon_edge")
    end

    inst:AddTag("sharp")
    inst:AddTag("wili_scimitar")
    if upgraded then
        inst:AddTag("wili_scimitar_upgraded")
    end
    inst.entity:SetPristine()

    if not TheWorld.ismastersim then
        return inst
    end

    inst._upgraded = upgraded == true

    inst:AddComponent("inspectable")

    inst:AddComponent("inventoryitem")
    if upgraded then
        inst.components.inventoryitem.atlasname = "images/inventoryimages/scimitar_upgraded.xml"
        inst.components.inventoryitem.imagename = "scimitar_upgraded"
    else
        inst.components.inventoryitem.atlasname = "images/inventoryimages/scimitar.xml"
    end

    inst:AddComponent("equippable")
    inst.components.equippable:SetOnEquip(onequip)
    inst.components.equippable:SetOnUnequip(onunequip)

    inst:AddComponent("weapon")
    inst.components.weapon:SetDamage(44)
    inst.components.weapon:SetRange(TUNING.BOOMERANG_DISTANCE, TUNING.BOOMERANG_DISTANCE + 1)
    inst.components.weapon.onattack = onattack

    if upgraded then
        inst:AddComponent("planardamage")
        inst.components.planardamage:SetBaseDamage(ScimitarUpgrade.UPGRADED_PLANAR_DAMAGE)

        local damagetypebonus = inst:AddComponent("damagetypebonus")
        damagetypebonus:AddBonus("shadow_aligned", inst, ScimitarUpgrade.UPGRADED_ALIGNMENT_BONUS)
        damagetypebonus:AddBonus("lunar_aligned", inst, ScimitarUpgrade.UPGRADED_ALIGNMENT_BONUS)

        inst.scrapbook_damage = 44
        inst.scrapbook_planardamage = ScimitarUpgrade.UPGRADED_PLANAR_DAMAGE
        inst.onPreBuilt = on_upgraded_prebuilt
    end

    local cave = TheWorld:HasTag("cave")
    inst._moon_key = cave and "cavemoonphase" or "moonphase"
    inst._wax_key = cave and "iscavewaxingmoon" or "iswaxingmoon"
    inst:WatchWorldState(inst._moon_key, update_moon)
    inst:WatchWorldState(inst._wax_key, update_moon)
    inst._on_edge_owner_removed = function()
        remove_edges(inst)
        if inst.components.inventoryitem == nil or inst.components.inventoryitem:IsHeld() then
            stop_eye_ai(inst)
        end
    end
    inst._on_owner_hit = function(owner, data)
        if data == nil or data.weapon ~= inst then return end
        local sweep = RecordSweep(inst, owner, data)
        spawn_hit_fx(inst, owner, data, sweep)
        if inst._upgraded then
            ScimitarUpgrade.ApplyLifeSteal(inst, owner, data.target)
        end
    end
    update_moon(inst)
    start_eye_ai(inst)
    inst:ListenForEvent("onputininventory", function()
        if inst._edge_owner == nil then
            stop_eye_ai(inst)
        end
    end)
    inst:ListenForEvent("ondropped", function()
        remove_edges(inst)
        start_eye_ai(inst)
    end)
    inst:ListenForEvent("onremove", function()
        stop_eye_ai(inst)
        remove_edges(inst)
    end)
    inst.OnEntitySleep = function(ent)
        if ent._edge_owner == nil then
            stop_eye_ai(ent)
        end
    end
    inst.OnEntityWake = function(ent)
        if ent._edge_owner ~= nil then
            start_eye_ai(ent)
        elseif ent.components.inventoryitem ~= nil and not ent.components.inventoryitem:IsHeld() then
            start_eye_ai(ent)
        end
    end
    return inst
end

local function fn()
    return make_scimitar(false)
end

local function upgraded_fn()
    return make_scimitar(true)
end

local function make_edge(bank)
    local inst = CreateEntity()
    inst.entity:AddTransform()
    inst.entity:AddAnimState()
    inst.entity:AddFollower()
    inst.entity:AddNetwork()
    inst:AddTag("FX")
    inst:AddTag("NOCLICK")
    inst.AnimState:SetBank(bank)
    inst.AnimState:SetBuild(bank)
    if inst.AnimState.SetSymbolBloom ~= nil then
        inst.AnimState:SetSymbolBloom("shiv_moon_edge")
    end
    inst:AddComponent("highlightchild")
    inst.entity:SetPristine()
    if not TheNet:IsDedicated() then
        BladeTrail.Attach(inst, bank == BANK_AWAKENED, MOON_PHASES,
            moon_edge_alpha, moon_edge_light_for, spine_flame_alpha)
    end
    if TheWorld.ismastersim then
        inst:AddComponent("colouradder")
        inst.persists = false
    end
    return inst
end

local function edge_fn()
    return make_edge(BANK)
end

local function edge_awakened_fn()
    return make_edge(BANK_AWAKENED)
end

-- Client-side contact flecks; only the impact position, direction, scale and phase are networked.
local function SpawnLocalHitFX(x, y, z, facing, phase, scale, upgraded)
    local fx = CreateEntity()
    fx.entity:AddTransform()
    fx.entity:AddAnimState()
    fx.entity:SetCanSleep(false)
    fx:AddTag("FX")
    fx:AddTag("NOCLICK")
    fx.persists = false
    fx.AnimState:SetBank(TRAIL_BANK)
    fx.AnimState:SetBuild(TRAIL_BANK)
    -- Swing overlays on the teleported attacker use final offsets 1..5.
    fx.AnimState:SetFinalOffset(6)
    fx.AnimState:SetSortWorldOffset(0, .15, 0)
    -- The camera only mirrors the shards towards the body. All clients
    -- use the same world-space contact point, including end-on strikes.
    local rad = facing * DEGREES
    local right = TheCamera ~= nil and TheCamera.GetRightVec ~= nil and TheCamera:GetRightVec() or nil
    local lateral = right and (math.cos(rad) * right.x - math.sin(rad) * right.z) or 0
    local flip = lateral < -.075
    fx.Transform:SetPosition(x, y, z)
    scale = scale * 3
    local light = hit_light[phase] or 0.5
    if upgraded then
        scale = scale * 1.15
        light = math.min(1.0, light + 0.20)
    end
    fx.AnimState:SetLightOverride(light)

    fx.AnimState:SetScale(flip and -scale or scale, scale)

    fx:ListenForEvent("animover", fx.Remove)
    local prefix = upgraded and "prism_impact_" or "silver_impact_"
    local clip = prefix .. phase
    fx.AnimState:PlayAnimation(clip)
    fx.AnimState:SetDeltaTimeMultiplier(.80)
end

local function PlayHitFX(inst)
    inst._play_pending = nil
    local raw_phase = inst._phase:value()
    if raw_phase == 0 or inst._played then
        return
    end
    local upgraded = raw_phase > UPGRADED_HIT_FLAG
    local phase_id = upgraded and (raw_phase - UPGRADED_HIT_FLAG) or raw_phase
    local phase = MOON_PHASES[phase_id]
    if phase == nil then
        return
    end
    inst._played = true
    local x, y, z = inst.Transform:GetWorldPosition()
    local facing = inst.Transform:GetRotation()
    local raw_scale = inst._scale:value()
    local scale = raw_scale > 0 and (raw_scale / 50) or 1
    SpawnLocalHitFX(x, y, z, facing, phase, scale, upgraded)
end

local function QueueHitFX(inst)
    if not inst._play_pending and not inst._played then
        inst._play_pending = inst:DoTaskInTime(0, PlayHitFX)
    end
end

local function SetupHitFX(inst, x, y, z, facing, phase, scale, upgraded)
    inst.Transform:SetPosition(x, y, z)
    inst.Transform:SetRotation(facing)
    inst._scale:set(math.clamp(math.floor((scale or 1) * 50 + 0.5), 1, 255))
    local phase_id = MOON_PHASE_ID[phase] or 1
    inst._phase:set(phase_id + (upgraded and UPGRADED_HIT_FLAG or 0))
    if not TheNet:IsDedicated() then
        QueueHitFX(inst)
    end
end

local function hit_fn()
    local inst = CreateEntity()
    inst.entity:AddTransform()
    inst.entity:AddNetwork()
    inst:AddTag("FX")
    inst:AddTag("NOCLICK")
    inst._scale = net_byte(inst.GUID, "wili_eclipse_hit_fx.scale")
    -- Zero until position, rotation and scale have been set.
    inst._phase = net_smallbyte(inst.GUID, "wili_eclipse_hit_fx.phase", "wilieclipsehitready")
    inst.entity:SetPristine()

    if not TheWorld.ismastersim then
        inst:ListenForEvent("wilieclipsehitready", QueueHitFX)
        QueueHitFX(inst)
        return inst
    end

    inst.persists = false
    inst.Setup = SetupHitFX
    inst:DoTaskInTime(1, inst.Remove)
    return inst
end

return Prefab("common/inventory/scimitar", fn, assets, { EDGE_FX, HIT_FX }),
       Prefab("common/inventory/scimitar_upgraded", upgraded_fn, awakened_assets, { EDGE_FX_AWAKENED, HIT_FX, "shadow_puff_large_front", "moonpulse_fx" }),
       Prefab(EDGE_FX, edge_fn, edge_assets),
       Prefab(EDGE_FX_AWAKENED, edge_awakened_fn, edge_awakened_assets),
       Prefab(HIT_FX, hit_fn, hit_assets)
