local MakePlayerCharacter = require "prefabs/player_common"
local BlinkOnHit = require "wili_blink"
local BodyFit = require "wili_body_fit"
local EyeAnim = require "wili_eye_anim"
local Revenge = require "wili_revenge"
local WiliSilence = require "wili_silence"
local Soul = require "wili_soul"
local PRD = require "wili_prd"

local WILI_SPEED_MULTIPLIER = 2.25

local oneshot_weapons = {
    nightsword = true,
    glasscutter = true,
    shovel_lunarplant = true,
    pickaxe_lunarplant = true,
    moonglassaxe = true,
    voidcloth_scythe = true,
    batbat = true,
    ruins_bat = true,
    shadow_battleaxe = true,
    sword_lunarplant = true,
    scimitar = true,
    scimitar_upgraded = true
}

local assets = {Asset("SCRIPT", "scripts/prefabs/player_common.lua"), Asset("SOUNDPACKAGE", "sound/wili.fev"),
                Asset("SOUND", "sound/wili_bank00.fsb"), Asset("ANIM", "anim/wili.zip"),
                Asset("ANIM", "anim/ghost_wili_build.zip"), Asset("ANIM", "anim/wili_eye_anim.zip")}
for _, build in ipairs(Revenge.builds) do
    table.insert(assets, Asset("ANIM", "anim/" .. build .. ".zip"))
end

-- Your character's stats
TUNING.WILI_HEALTH = 88
TUNING.WILI_HUNGER = 132
TUNING.WILI_SANITY = 176

-- Custom starting inventory (configured in modmain.lua)
local start_inv = {}
for k, v in pairs(TUNING.GAMEMODE_STARTING_ITEMS) do
    start_inv[string.lower(k)] = v.WILI
end
local prefabs = FlattenTree(start_inv, true)
table.insert(prefabs, "wili_blink_trail")
table.insert(prefabs, "wili_soul_release")

local MOONVISION_SOURCE = "wili_moonvision"
local IDENTITY_COLOURCUBE = "images/colour_cubes/identity_colourcube.tex"
local MOONVISION_COLOURCUBES = {
    day = IDENTITY_COLOURCUBE,
    dusk = IDENTITY_COLOURCUBE,
    night = IDENTITY_COLOURCUBE,
    full_moon = IDENTITY_COLOURCUBE
}

-- Personal visual ambient colours only: this does not illuminate the world.
-- Use the built-in neutral colour cube instead of the green moggles filter.
local MOONVISION_AMBIENT_COLOURS = {
    default = {colour = Vector3(.16, .29, .60), time = 8},
    FULL_MOON_COLOUR = {colour = Vector3(.16, .29, .60), time = 8},
    CAVE_COLOUR = {colour = Vector3(.16, .29, .60), time = 2}
}

local function IsWiliSleeping(inst)
    if inst._wili_is_sleeping ~= nil then
        return inst._wili_is_sleeping
    end
    if inst._wili_sleeping ~= nil then
        return inst._wili_sleeping:value()
    end
    return inst:HasTag("sleeping")
end

local function RefreshWiliNightVision(inst)
    local vision = inst.components.playervision
    if vision == nil then
        return
    end
    -- Ghost vision is synchronized on both peers. During resurrection the
    -- playerghost tag is removed later, so it must not gate this update.
    -- Suspend moonvision while sleeping so Winter's Feast trees (which check
    -- CanEntitySeePoint -> playervision:HasNightVision()) can deliver gifts.
    local enabled = not vision:HasGhostVision() and
                        not IsWiliSleeping(inst) and
                        (TheWorld:HasTag("cave") or TheWorld.state.isnight == true)
    if inst._wili_moonvision_active == enabled then
        return
    end
    inst._wili_moonvision_active = enabled
    if enabled then
        vision:PushForcedNightVision(MOONVISION_SOURCE, 0, MOONVISION_COLOURCUBES, true,
            MOONVISION_AMBIENT_COLOURS)
    else
        vision:PopForcedNightVision(MOONVISION_SOURCE)
    end
end

local function SetWiliSleeping(inst, sleeping)
    local flag = sleeping == true
    inst._wili_is_sleeping = flag
    if TheWorld ~= nil and TheWorld.ismastersim
        and inst._wili_sleeping ~= nil and inst._wili_sleeping:value() ~= flag then
        inst._wili_sleeping:set(flag)
    end
    RefreshWiliNightVision(inst)
end

local function IsWiliInSleepState(inst)
    if inst.sg ~= nil and inst.sg.HasAnyStateTag ~= nil then
        return inst.sg:HasAnyStateTag("sleeping", "tent", "bedroll", "knockout")
    end
    return inst:HasTag("sleeping")
end

local function RestoreWiliCollision(inst)
    if inst.components ~= nil and inst.components.drownable ~= nil then
        inst.components.drownable.enabled = false
    end
    if inst:HasTag("sitting_on_chair") then
        return
    end
    if inst.Physics ~= nil and inst.Physics:GetCollisionMask() ~= COLLISION.GROUND then
        inst.Physics:SetCollisionMask(COLLISION.GROUND)
    end
    local bit_lib = rawget(_G, "bit")
    if inst.sg ~= nil and inst.sg.statemem ~= nil and inst.sg.statemem.collisionmask ~= nil
        and bit_lib ~= nil and COLLISION ~= nil and COLLISION.LIMITS ~= nil then
        inst.sg.statemem.collisionmask = bit_lib.band(inst.sg.statemem.collisionmask, bit_lib.bnot(COLLISION.LIMITS))
    end
end

local function GuardWiliDrownable(inst)
    local drownable = inst.components ~= nil and inst.components.drownable or nil
    if drownable == nil or drownable._wili_guarded then
        return
    end
    drownable._wili_guarded = true
    drownable.enabled = false

    -- Wili walks on water innately. Components like IceSkater (Frosted Fin Cap /
    -- Elf Cap) unconditionally re-enable drownable and call CheckDrownable() inside
    -- Stop(), so prevent drownable from ever re-enabling or sinking Wili.
    if drownable.ShouldX_InternalCheck ~= nil then
        drownable.ShouldX_InternalCheck = function(self)
            self.enabled = false
            return false
        end
    end
    if drownable.ShouldDrown ~= nil then
        drownable.ShouldDrown = function(self)
            self.enabled = false
            return false
        end
    end
    if drownable.CheckDrownable ~= nil then
        drownable.CheckDrownable = function(self)
            self.enabled = false
            return false
        end
    end
end

local function EnsureWiliPathCaps(locomotor)
    if locomotor == nil then
        return
    end
    local pathcaps = locomotor.pathcaps
    if pathcaps == nil then
        pathcaps = { player = true, ignorecreep = true }
        locomotor.pathcaps = pathcaps
    end
    pathcaps.allowocean = true
    pathcaps.ignorewalls = true
    pathcaps.ignorecreep = true
end

local function ConfigureWiliLocomotor(inst)
    local locomotor = inst.components ~= nil and inst.components.locomotor or nil
    if locomotor == nil then
        return
    end

    EnsureWiliPathCaps(locomotor)
    if locomotor.SetAllowPlatformHopping ~= nil then
        locomotor:SetAllowPlatformHopping(false)
    else
        locomotor.allow_platform_hopping = false
    end

    if locomotor._wili_path_optimized then
        return
    end
    locomotor._wili_path_optimized = true

    -- Prevent IceSkater (iceskater_fx) or other effects from clearing
    -- Wili's innate allowocean / ignorewalls pathcaps.
    local old_adjust_pathcaps = locomotor.AdjustPathCaps
    if old_adjust_pathcaps ~= nil then
        locomotor.AdjustPathCaps = function(self, enabled, capname, ...)
            if not enabled and (capname == "allowocean" or capname == "ignorewalls") then
                EnsureWiliPathCaps(self)
                return
            end
            local ret = old_adjust_pathcaps(self, enabled, capname, ...)
            EnsureWiliPathCaps(self)
            return ret
        end
    end

    -- Keep platform auto-hopping disabled so Wili glides smoothly across
    -- water and onto/off boats without forced hop jumps or hop delays.
    local old_set_allow_hop = locomotor.SetAllowPlatformHopping
    if old_set_allow_hop ~= nil then
        locomotor.SetAllowPlatformHopping = function(self, _enabled, ...)
            return old_set_allow_hop(self, false, ...)
        end
    end

    -- Wili has COLLISION.GROUND-only physics and cannot drown or fall into
    -- cave void, so walls, fences, obstacles, ocean inlets, and cave chasms
    -- do not block her direct line of travel. Skip A* detours and walk
    -- straight to the destination on both server and predicting clients.
    local old_find_path = locomotor.FindPath
    if old_find_path ~= nil then
        locomotor.FindPath = function(self, ...)
            EnsureWiliPathCaps(self)
            if self.dest == nil or (self.dest.IsValid ~= nil and not self.dest:IsValid()) then
                return
            end
            if self.inst ~= nil and not self.inst:HasTag("sitting_on_chair") then
                if self.ResetPath ~= nil then
                    self:ResetPath()
                end
                self.lastdesttile = nil
                return
            end
            return old_find_path(self, ...)
        end
    end
end

-- When the character is revived from human
local function onbecamehuman(inst)
    -- Set speed and clear collides
    inst.components.locomotor:SetExternalSpeedMultiplier(inst, "wili_speed_mod", WILI_SPEED_MULTIPLIER)
    RestoreWiliCollision(inst)
    ConfigureWiliLocomotor(inst)
    SetWiliSleeping(inst, false)
end

local function onbecameghost(inst)
    -- Remove speed modifier when becoming a ghost
    inst.components.locomotor:RemoveExternalSpeedMultiplier(inst, "wili_speed_mod")
    ConfigureWiliLocomotor(inst)
    SetWiliSleeping(inst, false)
end

-- When loading or spawning the character
local function onload(inst, data)
    PRD.load(inst, data)
    inst:ListenForEvent("ms_respawnedfromghost", onbecamehuman)
    inst:ListenForEvent("ms_becameghost", onbecameghost)

    if inst:HasTag("playerghost") then
        onbecameghost(inst)
    else
        onbecamehuman(inst)
    end
end

-- This initializes for both the server and client. Tags can be added here.
local common_postinit = function(inst)
    BodyFit.common_init(inst)
    EyeAnim.install(inst)
    Revenge.install(inst)
    WiliSilence.common_init(inst)
    inst.ExtraConfigurePlayerLocomotor = ConfigureWiliLocomotor
    ConfigureWiliLocomotor(inst)
    -- Minimap icon
    inst.MiniMapEntity:SetIcon("wili.tex")
    inst:AddTag("wili_builder")
    local net_bool_fn = rawget(_G, "net_bool")
    if net_bool_fn ~= nil and inst.GUID ~= nil then
        inst._wili_sleeping = net_bool_fn(inst.GUID, "wili._wili_sleeping", "wilisleepingdirty")
        inst:ListenForEvent("wilisleepingdirty", RefreshWiliNightVision)
    end
    inst:ListenForEvent("ghostvision", RefreshWiliNightVision)
    inst:WatchWorldState("isnight", RefreshWiliNightVision)
    RefreshWiliNightVision(inst)
end

local oneshot_rate = TUNING.CHARACTER_PREFAB_MODCONFIGDATA["oneshotRate"]
local BASE_DAMAGE_MULT = 2
local ONESHOT_DAMAGE_MULT = 99999

-- Combat announces a primary attack after its range check, then calculates
-- damage. Scope the roll and the pre-death pose to that call, even if a hit
-- listener starts another attack before the first one returns.
local function InstallOneShot(inst)
    local combat = inst.components.combat
    local do_attack = combat.DoAttack
    local old_mult = combat.customdamagemultfn
    local active

    local function FinishAttack(parent, parent_hit, ok, ...)
        active, inst._wili_soul_hit = parent, parent_hit
        if not ok then error((...), 0) end
        return ...
    end

    combat.DoAttack = function(self, target, ...)
        local parent, parent_hit = active, inst._wili_soul_hit
        active = { target = target or self.target }
        Soul.clear(inst)
        return FinishAttack(parent, parent_hit, pcall(do_attack, self, target, ...))
    end

    inst:ListenForEvent("onattackother", function(player, data)
        if not active or active.checked or not data or data.target ~= active.target then return end
        active.checked = true
        local weapon = data.weapon
        if weapon and oneshot_weapons[weapon.prefab]
            and weapon == player.components.inventory:GetEquippedItem(EQUIPSLOTS.HANDS)
            and PRD.roll(player, "oneshot", oneshot_rate) then
            active.weapon = weapon
            player.SoundEmitter:PlaySound("wili/skill/coup_de_grace")
            Soul.arm(player, data.target)
        end
    end)

    -- The native multiplier affects ordinary damage before flat bonuses.
    -- Consume it once, before hooks, reflections or the secondary sweep run.
    combat.customdamagemultfn = function(player, target, weapon, mult, mount)
        local proc = active and weapon and active.weapon == weapon and active.target == target and mult ~= nil
        if proc then active.weapon = nil end
        local factor = old_mult and old_mult(player, target, weapon, mult, mount) or 1
        return proc and factor * (ONESHOT_DAMAGE_MULT / BASE_DAMAGE_MULT) or factor
    end
end

-- 下面代码是由于一些武器本身有特殊效果，因此需要将源代码移植
-- Wili supplies the drain below. Only restore the skin effect here,
-- so a single swing never applies a second health or sanity change.
local function PlayBatbatSkinFX(inst, target)
    local skin = inst:GetSkinName()
    local effects = skin and SKIN_FX_PREFAB[skin]
    local name = effects and effects[1]
    if not name or name == "" or not (target and target:IsValid() and target.components.combat) then
        return
    end
    local fx = SpawnPrefab(name)
    if fx then
        fx.entity:SetParent(target.entity)
        local follower = fx.entity:AddFollower()
        follower:FollowSymbol(target.GUID, target.components.combat.hiteffectsymbol, 0, 0, 0)
        if fx.OnFXSpawned then fx:OnFXSpawned(inst) end
    end
end

local function batbat_attack(inst, owner, target)
    BlinkOnHit(inst, owner, target)
    PlayBatbatSkinFX(inst, target)
    if owner.components.health and owner.components.health:GetPercent() < 1 and not target:HasTag("wall") then
        owner.components.health:DoDelta(TUNING.BATBAT_DRAIN, false, "batbat")
        owner.components.sanity:DoDelta(-TUNING.BATBAT_DRAIN * 0.5)
    end
end

local function NoHoles(pt)
    return not TheWorld.Map:IsPointNearHole(pt)
end
local function ruins_bat_attack(inst, owner, target)
    BlinkOnHit(inst, owner, target)
    if math.random() < 0.4 then
        local pt
        if target ~= nil and target:IsValid() then
            pt = target:GetPosition()
        else
            pt = owner:GetPosition()
            target = nil
        end
        local offset = FindWalkableOffset(pt, math.random() * TWOPI, 2, 3, false, true, NoHoles, false, true)
        if offset ~= nil then
            inst.SoundEmitter:PlaySound("dontstarve/common/shadowTentacleAttack_1")
            inst.SoundEmitter:PlaySound("dontstarve/common/shadowTentacleAttack_2")
            local tentacle = SpawnPrefab("shadowtentacle")
            if tentacle ~= nil then
                tentacle.owner = owner
                tentacle.Transform:SetPosition(pt.x + offset.x, 0, pt.z + offset.z)
                tentacle.components.combat:SetTarget(target)
            end
        end
    end
end

local function shadow_battleaxe_attack(inst, owner, target)
    BlinkOnHit(inst, owner, target)
    if target ~= nil and target:IsValid() then
        inst:DoAttackEffects(owner, target)
    end

    if target.components.health ~= nil and target.components.health:IsDead() then
        inst.components.hunger:DoDelta(TUNING.SHADOW_BATTLEAXE.HUNGER_GAIN_ONKILL, false)

        if inst._trackedentities[target] == nil then -- The tracking will give us the kill stack.
            local is_epic = inst:CheckForEpicCreatureKilled(target)

            if owner ~= nil and not is_epic then
                inst:SayRegularChatLine("creature_killed", owner)
            end
        end

    elseif inst:IsEpicCreature(target) and inst.epic_kill_count <
        TUNING.SHADOW_BATTLEAXE.LEVEL_THRESHOLDS[#TUNING.SHADOW_BATTLEAXE.LEVEL_THRESHOLDS] then
        inst:TrackTarget(target)
    end

    if inst._lifesteal == nil or inst._lifesteal <= 0 then
        return
    end

    inst:DoLifeSteal(owner, target)
end

local function glassglasscutter_attack(inst, owner, target)
    BlinkOnHit(inst, owner, target)
    inst.components.weapon.attackwear = target ~= nil and target:IsValid() and
                                            (target:HasTag("shadow") or target:HasTag("shadowminion") or
                                                target:HasTag("shadowchesspiece") or target:HasTag("stalker") or
                                                target:HasTag("stalkerminion") or target:HasTag("shadowthrall")) and
                                            TUNING.GLASSCUTTER.SHADOW_WEAR or 1
end

local function sword_lunarplant_attack(inst, owner, target)
    BlinkOnHit(inst, owner, target)
    if target ~= nil and target:IsValid() then
        SpawnPrefab("hitsparks_fx"):Setup(owner, target)
    end
end

local function moonglassaxe_attack(inst, owner, target)
    BlinkOnHit(inst, owner, target)
    inst.components.weapon.attackwear = target ~= nil and target:IsValid() and
                                            (target:HasTag("shadow") or target:HasTag("shadowminion") or
                                                target:HasTag("shadowchesspiece") or target:HasTag("stalker") or
                                                target:HasTag("stalkerminion")) and TUNING.MOONGLASSAXE.SHADOW_WEAR or
                                            TUNING.MOONGLASSAXE.ATTACKWEAR
end

local hitsparks_fx_colouroverride = {1, 0, 0}
local function voidcloth_scythe_attack(inst, owner, target)
    BlinkOnHit(inst, owner, target)
    if target ~= nil and target:IsValid() then
        local spark = SpawnPrefab("hitsparks_fx")
        spark:Setup(owner, target, nil, hitsparks_fx_colouroverride)
        spark.black:set(true)
    end
end

local attack_functions = {
    nightsword = BlinkOnHit,
    glasscutter = glassglasscutter_attack,
    shovel_lunarplant = BlinkOnHit,
    pickaxe_lunarplant = BlinkOnHit,
    moonglassaxe = moonglassaxe_attack,
    voidcloth_scythe = voidcloth_scythe_attack,
    batbat = batbat_attack,
    ruins_bat = ruins_bat_attack,
    sword_lunarplant = sword_lunarplant_attack,
    shadow_battleaxe = shadow_battleaxe_attack
}

-- 特殊武器切换武器代码
local function changeweapon(inst, data)
    if data == nil or data.eslot ~= EQUIPSLOTS.HANDS then
        return
    end

    local item = data.item
    local weapon = item ~= nil and item.components.weapon or nil
    local attack_fn = item ~= nil and attack_functions[item.prefab] or nil
    if weapon ~= nil and attack_fn ~= nil and weapon._wili_original == nil then
        weapon._wili_original = {
            onattack = weapon.onattack,
            attackrange = weapon.attackrange,
            hitrange = weapon.hitrange
        }
        weapon:SetRange(TUNING.BOOMERANG_DISTANCE, TUNING.BOOMERANG_DISTANCE + 1)
        weapon.onattack = attack_fn
    end
end

local function recoverweapon(inst, data)
    if data == nil or data.eslot ~= EQUIPSLOTS.HANDS then
        return
    end

    local item = data.item
    local weapon = item ~= nil and item.components.weapon or nil
    local original = weapon ~= nil and weapon._wili_original or nil
    if original ~= nil then
        weapon.onattack = original.onattack
        weapon:SetRange(original.attackrange, original.hitrange)
        -- Preserve an explicitly unset hit range as well as the networked attack range.
        weapon.hitrange = original.hitrange
        weapon._wili_original = nil
    end
end

local ZERO_DISTANCE = 10
local ZERO_DISTSQ = ZERO_DISTANCE * ZERO_DISTANCE
local UPDATE_SPAWNLIGHT_ONEOF_TAGS = {"HASHEATER", "spawnlight"}
local UPDATE_NOSPAWNLIGHT_MUST_TAGS = {"HASHEATER"}

local function OnTemperatureUpdate(self, dt, applyhealthdelta)
    self.externalheaterpower = 0
    self.delta = 0
    self.rate = 0

    if self.settemp ~= nil or self.inst.is_teleporting or
        (self.inst.components.health ~= nil and self.inst.components.health:IsInvincible()) then
        return
    end

    local x, y, z = self.inst.Transform:GetWorldPosition()

    -- Can override range, e.g. in special containers
    local mintemp = self.mintemp
    local maxtemp = self.maxtemp

    local owner = self.inst.components.inventoryitem ~= nil and self.inst.components.inventoryitem.owner or nil
    local inside_pocket_container = owner ~= nil and owner:HasTag("pocketdimension_container")

    local ambient_temperature = inside_pocket_container and TheWorld.state.temperature or GetTemperatureAtXZ(x, z)

    if owner ~= nil and owner:HasTag("fridge") and not owner:HasTag("nocool") then
        -- Inside a fridge, excluding icepack ("nocool")
        -- Don't cool it below freezing unless ambient temperature is below freezing
        mintemp = math.max(mintemp, math.min(0, ambient_temperature))
        self.rate = owner:HasTag("lowcool") and -.5 * TUNING.WARM_DEGREES_PER_SEC or -TUNING.WARM_DEGREES_PER_SEC
    else
        local sleepingbag_ambient_temp = self.inst.sleepingbag ~= nil and
                                             self.inst.sleepingbag.components.sleepingbag.ambient_temp
        if sleepingbag_ambient_temp then
            ambient_temperature = sleepingbag_ambient_temp
        end

        local ents
        if not inside_pocket_container then
            -- Prepare to figure out the temperature where we are standing
            ents = self.usespawnlight and
                       TheSim:FindEntities(x, y, z, ZERO_DISTANCE, nil, self.ignoreheatertags,
                    UPDATE_SPAWNLIGHT_ONEOF_TAGS) or
                       TheSim:FindEntities(x, y, z, ZERO_DISTANCE, UPDATE_NOSPAWNLIGHT_MUST_TAGS, self.ignoreheatertags)
            if self.usespawnlight and #ents > 0 then
                for i, v in ipairs(ents) do
                    if v.components.heater == nil and v:HasTag("spawnlight") then
                        ambient_temperature = math.clamp(ambient_temperature, 10, TUNING.OVERHEAT_TEMP - 20)
                        table.remove(ents, i)
                        break
                    end
                end
            end
        end

        if self.sheltered_level > 1 then
            ambient_temperature = math.min(ambient_temperature, self.overheattemp - 5)
        end

        self.delta = (ambient_temperature + self.totalmodifiers + self:GetMoisturePenalty()) - self.current
        -- print(self.delta + self.current, "initial target")

        if self.inst.components.inventory ~= nil then
            for k, v in pairs(self.inst.components.inventory.equipslots) do
                if v.components.heater ~= nil then
                    local heat = v.components.heater:GetEquippedHeat()
                    if heat ~= nil and ((heat > self.current and v.components.heater:IsExothermic()) or
                        (heat < self.current and v.components.heater:IsEndothermic())) then
                        self.delta = self.delta + heat - self.current
                    end
                end
            end
            for k, v in pairs(self.inst.components.inventory.itemslots) do
                if v.components.heater ~= nil then
                    local heat, carriedmult = v.components.heater:GetCarriedHeat()
                    if heat ~= nil and ((heat > self.current and v.components.heater:IsExothermic()) or
                        (heat < self.current and v.components.heater:IsEndothermic())) then
                        self.delta = self.delta + (heat - self.current) * carriedmult
                    end
                end
            end
            local overflow = self.inst.components.inventory:GetOverflowContainer()
            if overflow ~= nil then
                for k, v in pairs(overflow.slots) do
                    if v.components.heater ~= nil then
                        local heat, carriedmult = v.components.heater:GetCarriedHeat()
                        if heat ~= nil and ((heat > self.current and v.components.heater:IsExothermic()) or
                            (heat < self.current and v.components.heater:IsEndothermic())) then
                            self.delta = self.delta + (heat - self.current) * carriedmult
                        end
                    end
                end
            end
        end

        -- print(self.delta + self.current, "after carried/equipped")

        -- Recently eaten temperatured food is inherently equipped heat/cold
        if self.bellytemperaturedelta ~= nil and
            ((self.bellytemperaturedelta > 0 and self.current < TUNING.HOT_FOOD_WARMING_THRESHOLD) or
                (self.bellytemperaturedelta < 0 and self.current > TUNING.COLD_FOOD_CHILLING_THRESHOLD)) then
            self.delta = self.delta + self.bellytemperaturedelta
        end

        -- print(self.delta + self.current, "after belly")

        -- If very hot (basically only when have overheating screen effect showing) and under shelter, cool slightly
        if self.sheltered and self.current > TUNING.TREE_SHADE_COOLING_THRESHOLD then
            self.delta = self.delta - (self.current - TUNING.TREE_SHADE_COOLER)
        end

        -- print(self.delta + self.current, "after shelter")
        if not inside_pocket_container then
            for i, v in ipairs(ents) do
                if v ~= self.inst and not v:IsInLimbo() and v.components.heater ~= nil and
                    (v.components.heater:IsExothermic() or v.components.heater:IsEndothermic()) then

                    local heat = v.components.heater:GetHeat(self.inst)
                    if heat ~= nil then
                        -- This produces a gentle falloff from 1 to zero.
                        local heatfactor = 1 - self.inst:GetDistanceSqToInst(v) / ZERO_DISTSQ
                        if self.inst:GetIsWet() then
                            heatfactor = heatfactor * TUNING.WET_HEAT_FACTOR_PENALTY
                        end

                        if v.components.heater:IsExothermic() then
                            -- heating heatfactor is relative to 0 (freezing)
                            local warmingtemp = heat * heatfactor
                            if warmingtemp > self.current then
                                self.delta = self.delta + warmingtemp - self.current
                            end
                            self.externalheaterpower = self.externalheaterpower + warmingtemp
                        else -- if v.components.heater:IsEndothermic() then
                            -- cooling heatfactor is relative to overheattemp
                            local coolingtemp = (heat - self.overheattemp) * heatfactor + self.overheattemp
                            if coolingtemp < self.current then
                                self.delta = self.delta + coolingtemp - self.current
                            end
                        end
                    end
                end
            end
        end

        -- print(self.delta + self.current, "after heaters")

        -- Winter insulation only affects you when it's cold out, summer insulation only helps when it's warm
        if ambient_temperature >= TUNING.STARTING_TEMP then
            -- it's warm out
            if self.delta > 0 then
                -- If the player is heating up, defend using insulation.
                local winterInsulation, summerInsulation = self:GetInsulation()
                self.rate = math.min(self.delta, TUNING.SEG_TIME / (TUNING.SEG_TIME + summerInsulation))
            else
                -- If they are cooling, do it at full speed, and faster if they're overheated
                self.rate = math.max(self.delta, self.current >= self.overheattemp and -TUNING.THAW_DEGREES_PER_SEC or
                    -TUNING.WARM_DEGREES_PER_SEC)
            end
            -- it's cold out
        elseif self.delta < 0 then
            -- If the player is cooling, defend using insulation.
            local winterInsulation, summerInsulation = self:GetInsulation()
            self.rate = math.max(self.delta, -TUNING.SEG_TIME / (TUNING.SEG_TIME + winterInsulation))
        else
            -- If they are heating up, do it at full speed, and faster if they're freezing
            self.rate = math.min(self.delta,
                self.current <= 0 and TUNING.THAW_DEGREES_PER_SEC or TUNING.WARM_DEGREES_PER_SEC)
        end

        -- print(self.delta + self.current, "after insulation")
        -- print(self.rate, "final rate\n\n")
    end

    self.rate = self.rate * 2
    self:SetTemperature(math.clamp(self.current + self.rate * dt, mintemp, maxtemp))

    -- applyhealthdelta nil defaults to true
    if applyhealthdelta ~= false and self.inst.components.health ~= nil then
        if self.current < 0 then
            self.inst.components.health:DoDelta(-self.hurtrate * dt, true, "cold")
        elseif self.current > self.overheattemp then
            self.inst.components.health:DoDelta(-(self.overheathurtrate or self.hurtrate) * dt, true, "hot")
        end
    end
end

-- This initializes for the server only. Components are added here.
local master_postinit = function(inst)
    BodyFit.master_init(inst)
    WiliSilence.master_init(inst)
    local wisecracker = inst.components.wisecracker
    if wisecracker ~= nil then
        local old_update = wisecracker.OnUpdate
        wisecracker.OnUpdate = function(self, dt)
            -- Suppress only the two light-transition remarks. Keep other
            -- automatic speech, including food and fish buffs, in the original update.
            self.inlight = CanEntitySeeInDark(self.inst) or self.inst:IsInLight()
            return old_update(self, dt)
        end
    end

    inst.RestoreWiliCollision = RestoreWiliCollision
    inst.SetWiliSleeping = SetWiliSleeping
    GuardWiliDrownable(inst)

    local sleepingbaguser = inst.components.sleepingbaguser
    if sleepingbaguser ~= nil then
        local old_dosleep = sleepingbaguser.DoSleep
        if old_dosleep ~= nil then
            sleepingbaguser.DoSleep = function(self, bed, ...)
                SetWiliSleeping(self.inst, true)
                return old_dosleep(self, bed, ...)
            end
        end
        local old_dowakeup = sleepingbaguser.DoWakeUp
        if old_dowakeup ~= nil then
            sleepingbaguser.DoWakeUp = function(self, nostatechange, ...)
                SetWiliSleeping(self.inst, false)
                return old_dowakeup(self, nostatechange, ...)
            end
        end
    end

    -- clear collides after get up on chair or unequipping water/skate gear
    inst:ListenForEvent("newstate", function(inst)
        SetWiliSleeping(inst, IsWiliInSleepState(inst))
        if not inst:HasTag("sitting_on_chair") then
            -- 坐下时重新清除碰撞
            RestoreWiliCollision(inst)
        end
    end)
    inst:ListenForEvent("unequip", RestoreWiliCollision)
    inst:ListenForEvent("dismounted", RestoreWiliCollision)
    inst:ListenForEvent("stopiceskating", RestoreWiliCollision)

    RestoreWiliCollision(inst)
    ConfigureWiliLocomotor(inst)
    -- inst.Physics:ClearCollisionMask()
    inst.components.drownable.enabled = false
    -- Set starting inventory
    inst.starting_inventory = start_inv[TheNet:GetServerGameMode()] or start_inv.default

    -- Character voice audio & non-essential speech are silenced by WiliSilence.

    -- Stats	
    inst.components.health:SetMaxHealth(TUNING.WILI_HEALTH)
    inst.components.hunger:SetMax(TUNING.WILI_HUNGER)
    inst.components.sanity:SetMax(TUNING.WILI_SANITY)

    if TUNING.CHARACTER_PREFAB_MODCONFIGDATA["unlockTechTree"] ~= false then
        inst.components.builder.science_bonus = 3
        inst.components.builder.magic_bonus = 3
        inst.components.builder.ancient_bonus = 4
    end

    -- move
    inst.components.locomotor:SetExternalSpeedMultiplier(inst, "wili_speed_mod", WILI_SPEED_MULTIPLIER)

    -- Damage multiplier (optional)
    inst.components.combat.damagemultiplier = BASE_DAMAGE_MULT
    inst.components.combat.min_attack_period = 0.5
    inst.components.combat:SetAttackPeriod(0.5)

    -- Hunger rate (optional)
    inst.components.hunger.hungerrate = 0.25 * TUNING.WILSON_HUNGER_RATE

    -- hurtrate
    inst.components.temperature.hurtrate = 0.25

    inst.components.temperature.OnUpdate = OnTemperatureUpdate

    -- Reduced sanity drain
    inst.components.sanity.night_drain_mult = 0.1
    inst.components.sanity.neg_aura_mult = 0.1
    InstallOneShot(inst)
    inst:ListenForEvent("killed", Soul.on_killed)
    inst:ListenForEvent("equip", changeweapon)
    inst:ListenForEvent("unequip", recoverweapon)

    inst.OnSave = PRD.save
    inst.OnLoad = onload
    inst.OnNewSpawn = onload

end

return MakePlayerCharacter("wili", prefabs, assets, common_postinit, master_postinit, start_inv)
