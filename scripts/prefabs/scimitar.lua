local BlinkOnHit = require "wili_blink"
local ScimitarUpgrade = require "wili_scimitar_upgrade"

local BANK = "wili_eclipse_shiv"
local BANK_AWAKENED = "wili_eclipse_shiv_awakened"
local EDGE_FX = "wili_eclipse_shiv_edge_fx"
local EDGE_FX_AWAKENED = "wili_eclipse_shiv_awakened_edge_fx"
local SPINE_VFX = "wili_eclipse_shiv_vfx"
local SPINE_VFX_AWAKENED = "wili_eclipse_shiv_awakened_vfx"
local HIT_FX = "wili_eclipse_hit_fx"
local UPGRADED_HIT_FLAG = 16
local UPGRADED_HIT_TINT = { 0.06, 0.14, 0.17, 0 }

-- Native DST GPU particle textures & shaders (identical rendering path to torchfire_shadow / thurible_smoke / nightsword_lightsbane_fx)
local ANIM_SMOKE_TEXTURE = "fx/animsmoke.tex"
local EMBER_TEXTURE = "fx/pixel.tex"
local REVEAL_SHADER = "shaders/vfx_particle_reveal.ksh"
local ADD_SHADER = "shaders/vfx_particle_add.ksh"

-- Exact outer dorsal spine ridge center in swap_object local coordinates (projected from SPINE_SLOT_LINES)
local SPINE_HELD_X = -24
local SPINE_HELD_Y = 64

-- Mod asset registration resolves file paths in place. Give each prefab its own Asset.
local edge_assets = {Asset("ANIM", "anim/wili_eclipse_shiv.zip")}
local edge_awakened_assets = {Asset("ANIM", "anim/wili_eclipse_shiv_awakened.zip")}
local hit_assets = {Asset("ANIM", "anim/wili_eclipse_hit_fx.zip")}
local vfx_assets = {
    Asset("IMAGE", ANIM_SMOKE_TEXTURE),
    Asset("SHADER", REVEAL_SHADER),
}
local vfx_awakened_assets = {
    Asset("IMAGE", ANIM_SMOKE_TEXTURE),
    Asset("IMAGE", EMBER_TEXTURE),
    Asset("SHADER", REVEAL_SHADER),
    Asset("SHADER", ADD_SHADER),
}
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

-- FollowSymbol uses an exclusive end frame, as on the native lunar plant sword.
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
    new = 0.00, waxing_quarter = 0.56, waxing_half = 0.78, waxing_threequarter = 0.90,
    full = 1.00, waning_threequarter = 0.84, waning_half = 0.68, waning_quarter = 0.48,
}
-- Shadow smoke emission multiplier by moon phase index (richest on New Moon, sleek & alive on Full Moon)
local VFX_SHADOW_RATE = { 1.00, 0.92, 0.85, 0.76, 0.66, 0.80, 0.88, 0.95 }
-- Keep the blade-current hit slash readable in daylight, night and caves.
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

-- Independent network proxy keeps playing even if the victim dies on the same frame.
local function spawn_hit_fx(inst, owner, data)
    if data == nil or data.weapon ~= inst or not (data.target and data.target:IsValid()) then return end
    local target = data.target
    local fx = SpawnPrefab(HIT_FX)
    if fx == nil then return end

    local tx, ty, tz = target.Transform:GetWorldPosition()
    local radius = target.GetPhysicsRadius ~= nil and target:GetPhysicsRadius(0) or 0
    local y_offset = math.min(1.8, 0.55 + radius * 0.55)
    local scale = math.min(1.55, 0.92 + radius * 0.22)
    local facing = 0
    if owner ~= nil and owner:IsValid() and owner.Transform ~= nil then
        local ox, _, oz = owner.Transform:GetWorldPosition()
        local dx, dz = tx - ox, tz - oz
        if dx * dx + dz * dz > 0.01 then
            facing = math.atan2(-dz, dx) * RADIANS
        else
            facing = owner.Transform:GetRotation()
        end
    end
    fx:Setup(tx, ty + y_offset, tz, facing, inst._moon, scale, inst._upgraded)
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

local function vfx_prefab_for(upgraded)
    return upgraded and SPINE_VFX_AWAKENED or SPINE_VFX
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

local function clear_spine_vfx(inst)
    local vfx = inst._spine_vfx
    inst._spine_vfx = nil
    if vfx ~= nil and vfx:IsValid() then
        vfx:Remove()
    end
end

local function sync_spine_vfx_phase(inst)
    local vfx = inst._spine_vfx
    if vfx ~= nil and vfx:IsValid() and vfx._phase ~= nil then
        vfx._phase:set(MOON_PHASE_ID[inst._moon or "new"] or 1)
    end
end

local function attach_spine_vfx(inst, owner)
    clear_spine_vfx(inst)
    local vfx = SpawnPrefab(vfx_prefab_for(inst._upgraded))
    if vfx == nil then return end
    inst._spine_vfx = vfx
    if vfx._phase ~= nil then
        vfx._phase:set(MOON_PHASE_ID[inst._moon or "new"] or 1)
    end
    if owner ~= nil and owner:IsValid() then
        if vfx._is_held ~= nil then
            vfx._is_held:set(true)
        end
        vfx.entity:SetParent(owner.entity)
        if vfx.Follower ~= nil then
            vfx.Follower:FollowSymbol(owner.GUID, "swap_object", SPINE_HELD_X, SPINE_HELD_Y, 0)
        end
    else
        if vfx._is_held ~= nil then
            vfx._is_held:set(false)
        end
        vfx.entity:SetParent(inst.entity)
        vfx.Transform:SetPosition(0, 0, 0)
    end
end

local function play_edge(fx, slot, phase, eye_pose, upgraded)
    apply_moon_edge_style(fx.AnimState, "shiv_moon_edge", phase, upgraded)
    fx.AnimState:PlayAnimation(slot.clip .. phase, true)
    apply_eye_to_fx(fx, phase, eye_pose or "center", upgraded)
end

local function show_weapon(owner, phase, upgraded)
    -- The ring, wrapped grip, guard, blade and spine are one owner-drawn lossless RGBA sprite.
    -- The two native follower slots carry SetSymbolBloom moonlight edge, Shadow Atrium vein pulse, and living Phase Eye.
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
    inst.AnimState:PlayAnimation("ground_" .. phase, true)
    if inst._edge_owner ~= nil then
        show_weapon(inst._edge_owner, phase, inst._upgraded)
    end
    if inst._edges ~= nil then
        for i, fx in ipairs(inst._edges) do
            play_edge(fx, held_frames[i], phase, inst._eye_pose, inst._upgraded)
        end
    end
    sync_spine_vfx_phase(inst)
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
    clear_spine_vfx(inst)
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
    attach_spine_vfx(inst, owner)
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

local function onattack(inst, owner, target)
    if not BlinkOnHit(inst, owner, target) then
        return
    end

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
        spawn_hit_fx(inst, owner, data)
        if inst._upgraded then
            ScimitarUpgrade.ApplyLifeSteal(inst, owner, data.target)
        end
    end
    update_moon(inst)
    start_eye_ai(inst)
    if inst.components.inventoryitem == nil or not inst.components.inventoryitem:IsHeld() then
        attach_spine_vfx(inst, nil)
    end
    inst:ListenForEvent("onputininventory", function()
        if inst._edge_owner == nil then
            stop_eye_ai(inst)
            clear_spine_vfx(inst)
        end
    end)
    inst:ListenForEvent("ondropped", function()
        remove_edges(inst)
        start_eye_ai(inst)
        attach_spine_vfx(inst, nil)
    end)
    inst:ListenForEvent("onremove", function()
        stop_eye_ai(inst)
        remove_edges(inst)
    end)
    inst.OnEntitySleep = function(ent)
        if ent._edge_owner == nil then
            stop_eye_ai(ent)
            clear_spine_vfx(ent)
        end
    end
    inst.OnEntityWake = function(ent)
        if ent._edge_owner ~= nil then
            start_eye_ai(ent)
        elseif ent.components.inventoryitem ~= nil and not ent.components.inventoryitem:IsHeld() then
            start_eye_ai(ent)
            attach_spine_vfx(ent, nil)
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

--------------------------------------------------------------------------
-- Native DST 60 FPS GPU Particle VFX (dorsal shadow smoke + Awakened subtle crimson embers)
--------------------------------------------------------------------------
local SMOKE_COLOUR_ENVELOPE = "wili_eclipse_shiv_smoke_col"
local SMOKE_SCALE_ENVELOPE = "wili_eclipse_shiv_smoke_scale"
local CRIMSON_COLOUR_ENVELOPE = "wili_eclipse_shiv_crimson_col"
local CRIMSON_SCALE_ENVELOPE = "wili_eclipse_shiv_crimson_scale"
local EMBER_COLOUR_ENVELOPE = "wili_eclipse_shiv_ember_col"
local EMBER_SCALE_ENVELOPE = "wili_eclipse_shiv_ember_scale"

local SMOKE_MAX_LIFETIME = 0.28
local CRIMSON_MAX_LIFETIME = 0.22
local EMBER_MAX_LIFETIME = 0.26

local vfx_envelopes_initialized = false

local function IntColour(r, g, b, a)
    return { r / 255, g / 255, b / 255, a / 255 }
end

local function InitVfxEnvelopes()
    if vfx_envelopes_initialized or EnvelopeManager == nil then
        return
    end
    vfx_envelopes_initialized = true

    -- Compact velvety pitch-black dorsal shadow flames (short tapered tongues hugging the spine, zero giant smoke cloud)
    EnvelopeManager:AddColourEnvelope(SMOKE_COLOUR_ENVELOPE, {
        { 0.00, IntColour(8, 8, 10, 0) },
        { 0.16, IntColour(6, 6, 8, 225) },
        { 0.58, IntColour(5, 5, 7, 195) },
        { 0.85, IntColour(4, 4, 6, 85) },
        { 1.00, IntColour(4, 4, 6, 0) },
    })
    local smoke_w = 0.044
    local smoke_h = 0.056
    EnvelopeManager:AddVector2Envelope(SMOKE_SCALE_ENVELOPE, {
        { 0.00, { smoke_w * 0.55, smoke_h * 0.55 } },
        { 0.24, { smoke_w * 1.00, smoke_h * 1.00 } },
        { 0.62, { smoke_w * 0.86, smoke_h * 0.92 } },
        { 1.00, { smoke_w * 0.34, smoke_h * 0.44 } },
    })

    -- Awakened ONLY: restrained deep Nightmare-Fuel dark crimson heart tucked strictly inside the compact black flames
    EnvelopeManager:AddColourEnvelope(CRIMSON_COLOUR_ENVELOPE, {
        { 0.00, IntColour(96, 12, 18, 0) },
        { 0.24, IntColour(122, 16, 22, 130) },
        { 0.65, IntColour(84, 10, 14, 85) },
        { 1.00, IntColour(48, 5, 8, 0) },
    })
    local crimson_w = 0.024
    local crimson_h = 0.032
    EnvelopeManager:AddVector2Envelope(CRIMSON_SCALE_ENVELOPE, {
        { 0.00, { crimson_w * 0.55, crimson_h * 0.55 } },
        { 0.30, { crimson_w * 1.00, crimson_h * 1.00 } },
        { 0.72, { crimson_w * 0.82, crimson_h * 0.88 } },
        { 1.00, { crimson_w * 0.35, crimson_h * 0.45 } },
    })

    -- Awakened ONLY: ultra-delicate pinpoint Nightmare-Fuel crimson micro-embers with native GPU Bloom
    EnvelopeManager:AddColourEnvelope(EMBER_COLOUR_ENVELOPE, {
        { 0.00, IntColour(175, 32, 40, 155) },
        { 0.45, IntColour(130, 18, 24, 96) },
        { 1.00, IntColour(52, 6, 10, 0) },
    })
    EnvelopeManager:AddVector2Envelope(EMBER_SCALE_ENVELOPE, {
        { 0.00, { 0.013, 0.013 } },
        { 0.50, { 0.010, 0.010 } },
        { 1.00, { 0.005, 0.005 } },
    })
end

local function make_spine_vfx(upgraded)
    local inst = CreateEntity()
    inst.entity:AddTransform()
    inst.entity:AddFollower()
    inst.entity:AddNetwork()
    inst:AddTag("FX")
    inst:AddTag("NOCLICK")

    inst._phase = net_smallbyte(inst.GUID, "wili_eclipse_shiv_vfx.phase")
    inst._phase:set(1)
    inst._is_held = net_bool ~= nil and net_bool(inst.GUID, "wili_eclipse_shiv_vfx.is_held") or nil
    if inst._is_held ~= nil then
        inst._is_held:set(false)
    end

    inst.entity:SetPristine()

    if not TheNet:IsDedicated() and inst.entity.AddVFXEffect ~= nil and EmitterManager ~= nil then
        InitVfxEnvelopes()

        local effect = inst.entity:AddVFXEffect()
        effect:InitEmitters(upgraded and 3 or 1)

        -- Emitter 0: Compact velvety pitch-black dorsal shadow flames (strictly behind blade & Phase Eye)
        effect:SetRenderResources(0, ANIM_SMOKE_TEXTURE, REVEAL_SHADER)
        effect:SetMaxNumParticles(0, 96)
        effect:SetRotationStatus(0, true)
        effect:SetMaxLifetime(0, SMOKE_MAX_LIFETIME)
        effect:SetColourEnvelope(0, SMOKE_COLOUR_ENVELOPE)
        effect:SetScaleEnvelope(0, SMOKE_SCALE_ENVELOPE)
        effect:SetBlendMode(0, BLENDMODE.AlphaBlended)
        effect:EnableBloomPass(0, false)
        effect:SetUVFrameSize(0, 1, 1)
        effect:SetSortOrder(0, 0)
        effect:SetSortOffset(0, -3)
        effect:SetRadius(0, 2.0)
        effect:SetDragCoefficient(0, 0.14)
        if effect.SetKillOnEntityDeath ~= nil then
            effect:SetKillOnEntityDeath(0, true)
        end

        if upgraded then
            -- Emitter 1: Subtle deep Nightmare-Fuel dark-crimson inner heart wisps
            effect:SetRenderResources(1, ANIM_SMOKE_TEXTURE, REVEAL_SHADER)
            effect:SetMaxNumParticles(1, 48)
            effect:SetRotationStatus(1, true)
            effect:SetMaxLifetime(1, CRIMSON_MAX_LIFETIME)
            effect:SetColourEnvelope(1, CRIMSON_COLOUR_ENVELOPE)
            effect:SetScaleEnvelope(1, CRIMSON_SCALE_ENVELOPE)
            effect:SetBlendMode(1, BLENDMODE.AlphaBlended)
            effect:EnableBloomPass(1, false)
            effect:SetUVFrameSize(1, 1, 1)
            effect:SetSortOrder(1, 0)
            effect:SetSortOffset(1, -2)
            effect:SetDragCoefficient(1, 0.16)
            if effect.SetKillOnEntityDeath ~= nil then
                effect:SetKillOnEntityDeath(1, true)
            end

            -- Emitter 2: Ultra-delicate pinpoint crimson micro-embers with native GPU Bloom
            effect:SetRenderResources(2, EMBER_TEXTURE, ADD_SHADER)
            effect:SetMaxNumParticles(2, 32)
            effect:SetMaxLifetime(2, EMBER_MAX_LIFETIME)
            effect:SetColourEnvelope(2, EMBER_COLOUR_ENVELOPE)
            effect:SetScaleEnvelope(2, EMBER_SCALE_ENVELOPE)
            effect:SetBlendMode(2, BLENDMODE.Additive)
            effect:EnableBloomPass(2, true)
            effect:SetSortOrder(2, 0)
            effect:SetSortOffset(2, -1)
            effect:SetDragCoefficient(2, 0.14)
            if effect.SetKillOnEntityDeath ~= nil then
                effect:SetKillOnEntityDeath(2, true)
            end
        end

        local tick_time = TheSim ~= nil and TheSim:GetTickTime() or (1 / 30)
        local smoke_accum = 0
        local crimson_accum = 0
        local ember_accum = 0
        local rand_unit = UnitRand or function() return math.random() * 2 - 1 end

        EmitterManager:AddEmitter(inst, nil, function()
            local parent = inst.entity:GetParent()
            if parent == nil or not parent:IsValid() then
                return
            end
            if parent:HasTag("playerghost") then
                return
            end
            local is_held = inst._is_held ~= nil and inst._is_held:value()
            if is_held and parent.AnimState ~= nil then
                if parent.AnimState:IsCurrentAnimation("sleep_loop")
                    or parent.AnimState:IsCurrentAnimation("bedroll_sleep_loop") then
                    return
                end
            end

            local phase_rate = VFX_SHADOW_RATE[inst._phase:value()] or 0.85

            -- Smooth movement trail boost when Wili runs or strikes (ignores blink teleports > 2.5 units)
            local move_boost = 0
            if is_held and parent.Transform ~= nil then
                local px, py, pz = parent.Transform:GetWorldPosition()
                if inst._last_px ~= nil then
                    local dx, dz = px - inst._last_px, pz - inst._last_pz
                    local dist = math.sqrt(dx * dx + dz * dz)
                    if dist < 2.5 then
                        move_boost = math.clamp(dist * 4.5, 0, 1)
                    end
                end
                inst._last_px, inst._last_py, inst._last_pz = px, py, pz
            else
                inst._last_px = nil
            end

            -- Camera-aligned screen basis so flames ALWAYS stay strictly on the dorsal spine & behind the blade
            -- regardless of camera rotation (exact technique used by nightsword_lightsbane_fx).
            local right = TheCamera ~= nil and TheCamera.GetRightVec ~= nil and TheCamera:GetRightVec() or nil
            local down = TheCamera ~= nil and TheCamera.GetDownVec ~= nil and TheCamera:GetDownVec() or nil
            local rx, rz = right ~= nil and right.x or 1, right ~= nil and right.z or 0
            local dx_cam, dz_cam = down ~= nil and down.x or 0, down ~= nil and down.z or 1

            local function spine_pos(u, jitter)
                -- u in [-1, 1]: -1 = lower Slot 3, 0 = middle Slot 2, +1 = upper Slot 1 beside Eye
                local py, side_shift, depth_shift
                if is_held then
                    -- Held FollowSymbol(-24, 64) sits on the outer dorsal spine & auto-mirrors left/right!
                    py = 0.14 * u
                    side_shift = 0.0
                    depth_shift = -0.035
                else
                    -- Planted ground dagger: exact outer dorsal spine from Slot 3 (-0.098, y=0.11) to Slot 1 (-0.042, y=0.43)
                    py = 0.27 + 0.16 * u
                    side_shift = -0.070 + 0.028 * u
                    depth_shift = -0.035
                end
                local jx = jitter * rand_unit()
                local jz = jitter * rand_unit()
                local px = rx * side_shift + dx_cam * depth_shift + jx
                local pz = rz * side_shift + dz_cam * depth_shift + jz
                return px, py, pz
            end

            -- Subtle outward-left wind lick on planted ground dagger so flames drift off the left spine, never behind the right edge
            local wind_side = is_held and 0.0 or -0.0032
            local flutter = is_held and 0.0025 or 0.0022

            local smoke_pps = (18.0 + 10.0 * phase_rate) * (1.0 + 0.45 * move_boost)
            smoke_accum = smoke_accum + smoke_pps * tick_time
            while smoke_accum >= 1.0 do
                smoke_accum = smoke_accum - 1.0
                local px, py, pz = spine_pos(rand_unit(), 0.010)
                local vx = rx * wind_side + flutter * rand_unit()
                local vy = 0.015 + 0.007 * math.random()
                local vz = rz * wind_side + flutter * rand_unit()
                local lt = SMOKE_MAX_LIFETIME * (0.80 + 0.25 * math.random())
                effect:AddRotatingParticleUV(0, lt, px, py, pz, vx, vy, vz, math.random() * 360, rand_unit() * 2.0, 0, 0)
            end

            if upgraded then
                local crimson_pps = (6.0 + 3.5 * phase_rate) * (1.0 + 0.30 * move_boost)
                crimson_accum = crimson_accum + crimson_pps * tick_time
                while crimson_accum >= 1.0 do
                    crimson_accum = crimson_accum - 1.0
                    local px, py, pz = spine_pos(rand_unit() * 0.85, 0.007)
                    local vx = rx * (wind_side * 0.8) + 0.0020 * rand_unit()
                    local vy = 0.012 + 0.006 * math.random()
                    local vz = rz * (wind_side * 0.8) + 0.0020 * rand_unit()
                    local lt = CRIMSON_MAX_LIFETIME * (0.80 + 0.25 * math.random())
                    effect:AddRotatingParticleUV(1, lt, px, py, pz, vx, vy, vz, math.random() * 360, rand_unit() * 1.4, 0, 0)
                end

                local ember_pps = (2.5 + 1.5 * phase_rate) * (1.0 + 0.45 * move_boost)
                ember_accum = ember_accum + ember_pps * tick_time
                while ember_accum >= 1.0 do
                    ember_accum = ember_accum - 1.0
                    local px, py, pz = spine_pos(rand_unit(), 0.012)
                    local vx = rx * (wind_side * 1.1) + 0.0040 * rand_unit()
                    local vy = 0.022 + 0.011 * math.random()
                    local vz = rz * (wind_side * 1.1) + 0.0040 * rand_unit()
                    local lt = EMBER_MAX_LIFETIME * (0.75 + 0.30 * math.random())
                    effect:AddParticle(2, lt, px, py, pz, vx, vy, vz)
                end
            end
        end)
    end

    if not TheWorld.ismastersim then
        return inst
    end

    inst.persists = false
    return inst
end

local function spine_vfx_fn()
    return make_spine_vfx(false)
end

local function spine_vfx_awakened_fn()
    return make_spine_vfx(true)
end

-- Client-side one-shot slash FX; only the impact position, direction, scale and phase are networked.
local function SpawnLocalHitFX(x, y, z, facing, phase, scale, upgraded)
    local fx = CreateEntity()
    fx.entity:AddTransform()
    fx.entity:AddAnimState()
    fx.entity:SetCanSleep(false)
    fx:AddTag("FX")
    fx:AddTag("NOCLICK")
    fx.persists = false
    fx.Transform:SetPosition(x, y, z)
    fx.AnimState:SetBank(HIT_FX)
    fx.AnimState:SetBuild(HIT_FX)
    fx.AnimState:SetFinalOffset(1)
    local light = hit_light[phase] or 0.5
    if upgraded then
        scale = scale * 1.15
        light = math.min(1.0, light + 0.20)
        fx.AnimState:SetAddColour(UPGRADED_HIT_TINT[1], UPGRADED_HIT_TINT[2], UPGRADED_HIT_TINT[3], UPGRADED_HIT_TINT[4])
    end
    fx.AnimState:SetLightOverride(light)

    -- Mirror horizontally when Wili strikes left-to-right on this client's screen
    -- so the crescent blade-current sweeps along the attack direction.
    local rad = facing * DEGREES
    local right = TheCamera ~= nil and TheCamera.GetRightVec ~= nil and TheCamera:GetRightVec() or nil
    local flip = right ~= nil and (math.cos(rad) * right.x - math.sin(rad) * right.z) > 0
    fx.AnimState:SetScale(flip and -scale or scale, scale)

    fx:ListenForEvent("animover", fx.Remove)
    fx.AnimState:PlayAnimation("hit_" .. phase)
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

return Prefab("common/inventory/scimitar", fn, assets, { EDGE_FX, SPINE_VFX, HIT_FX }),
       Prefab("common/inventory/scimitar_upgraded", upgraded_fn, awakened_assets, { EDGE_FX_AWAKENED, SPINE_VFX_AWAKENED, HIT_FX, "shadow_puff_large_front", "moonpulse_fx" }),
       Prefab(EDGE_FX, edge_fn, edge_assets),
       Prefab(EDGE_FX_AWAKENED, edge_awakened_fn, edge_awakened_assets),
       Prefab(SPINE_VFX, spine_vfx_fn, vfx_assets),
       Prefab(SPINE_VFX_AWAKENED, spine_vfx_awakened_fn, vfx_awakened_assets),
       Prefab(HIT_FX, hit_fn, hit_assets)
