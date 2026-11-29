-- Upgrade validation, ingredient selection, and combat helpers for Wili's
-- awakened Silver Moon Scimitar ("scimitar_upgraded").

local UPGRADED_PREFAB = "scimitar_upgraded"
local UPGRADED_PLANAR_DAMAGE = 30
local UPGRADED_HEAL_AMOUNT = 10
local UPGRADED_ALIGNMENT_BONUS = 1.1
local MAX_SHADOW_BATTLEAXE_TAG = "wili_max_shadow_battleaxe"
local FAIL_REASON = "WILI_NEED_MAX_SHADOW_BATTLEAXE"

local FALLBACK_NON_LIFEFORM_TAGS = {
    "structure",
    "wall",
    "balloon",
    "groundspike",
    "smashable",
    "veggie",
}

local function round_biased_up(value)
    if RoundBiasedUp ~= nil then
        return RoundBiasedUp(value)
    end
    return math.floor(value + 0.5)
end

local function GetShadowBattleaxeMaxLevel()
    local cfg = TUNING ~= nil and TUNING.SHADOW_BATTLEAXE or nil
    local thresholds = cfg ~= nil and cfg.LEVEL_THRESHOLDS or nil
    if thresholds ~= nil and #thresholds > 0 then
        return #thresholds
    end
    return 4
end

local function IsMaxLevelShadowBattleaxe(item)
    if item == nil or item.prefab ~= "shadow_battleaxe" then
        return false
    end
    if item.IsValid ~= nil and not item:IsValid() then
        return false
    end
    if item.HasTag ~= nil and (item:HasTag("broken") or item:HasTag("nocrafting")) then
        return false
    end
    if item.level ~= nil then
        return item.level >= GetShadowBattleaxeMaxLevel()
    end
    return item.HasTag ~= nil and item:HasTag(MAX_SHADOW_BATTLEAXE_TAG)
end

local function SyncShadowBattleaxeTag(inst)
    if inst == nil or inst.AddTag == nil or inst.RemoveTag == nil then
        return
    end
    if IsMaxLevelShadowBattleaxe(inst) then
        inst:AddTag(MAX_SHADOW_BATTLEAXE_TAG)
    else
        inst:RemoveTag(MAX_SHADOW_BATTLEAXE_TAG)
    end
end

local function collect_from_slots(slots, maxslots, reverse_order, found, count, amount)
    if slots == nil or maxslots == nil or maxslots <= 0 then
        return count
    end
    local start_idx = reverse_order and maxslots or 1
    local end_idx = reverse_order and 1 or maxslots
    local step = reverse_order and -1 or 1
    for i = start_idx, end_idx, step do
        if count >= amount then
            return count
        end
        local item = slots[i]
        if item ~= nil and found[item] == nil and IsMaxLevelShadowBattleaxe(item) then
            found[item] = 1
            count = count + 1
        end
    end
    return count
end

-- Search the exact same crafting locations as Inventory:GetCraftingIngredient
-- (open containers, inventory slots, overflow backpack, and active cursor item),
-- selecting only intact max-level Shadow Mauls.
local function FindMaxLevelShadowBattleaxes(inventory, amount)
    amount = amount or 1
    local found = {}
    local count = 0
    if inventory == nil or amount <= 0 then
        return found, 0
    end

    local overflow = inventory.GetOverflowContainer ~= nil and inventory:GetOverflowContainer() or nil

    if inventory.opencontainers ~= nil then
        for container_inst in pairs(inventory.opencontainers) do
            if count >= amount then
                return found, count
            end
            local comps = container_inst.components
            local container = comps ~= nil and (comps.container or comps.inventory) or nil
            if container ~= nil and container ~= overflow and not container.excludefromcrafting then
                if container.slots ~= nil then
                    count = collect_from_slots(container.slots, container.numslots or #container.slots, true, found, count, amount)
                elseif container.itemslots ~= nil then
                    count = collect_from_slots(container.itemslots, container.maxslots or #container.itemslots, true, found, count, amount)
                end
            end
        end
    end

    if count < amount then
        count = collect_from_slots(inventory.itemslots, inventory.maxslots or (inventory.itemslots and #inventory.itemslots or 0), false, found, count, amount)
    end

    if count < amount and overflow ~= nil then
        if overflow.slots ~= nil then
            count = collect_from_slots(overflow.slots, overflow.numslots or #overflow.slots, false, found, count, amount)
        elseif overflow.itemslots ~= nil then
            count = collect_from_slots(overflow.itemslots, overflow.maxslots or #overflow.itemslots, false, found, count, amount)
        end
    end

    if count < amount and inventory.activeitem ~= nil then
        local active = inventory.activeitem
        if found[active] == nil and IsMaxLevelShadowBattleaxe(active) then
            found[active] = 1
            count = count + 1
        end
    end

    return found, count
end

local function get_required_battleaxe_amount(recipe, ingredientmod)
    local base_amount = 1
    if recipe ~= nil and recipe.ingredients ~= nil then
        for _, ing in ipairs(recipe.ingredients) do
            if ing.type == "shadow_battleaxe" then
                base_amount = ing.amount
                break
            end
        end
    end
    return math.max(1, round_biased_up(base_amount * (ingredientmod or 1)))
end

local function CanBuild(recipe, builder_inst)
    if builder_inst == nil or builder_inst.components == nil then
        return false, FAIL_REASON
    end
    local builder = builder_inst.components.builder
    if builder ~= nil and builder.freebuildmode then
        return true
    end
    local inventory = builder_inst.components.inventory
    local needed = get_required_battleaxe_amount(recipe, builder ~= nil and builder.ingredientmod or 1)
    local _, count = FindMaxLevelShadowBattleaxes(inventory, needed)
    if count < needed then
        return false, FAIL_REASON
    end
    return true
end

local function PatchIngredients(builder, recname, ingredients)
    if recname ~= UPGRADED_PREFAB or ingredients == nil or builder == nil or builder.freebuildmode then
        return ingredients
    end
    local current = ingredients.shadow_battleaxe
    if current == nil then
        return ingredients
    end
    local needed = 0
    for _, stack in pairs(current) do
        needed = needed + stack
    end
    if needed <= 0 then
        needed = 1
    end
    local inventory = builder.inst ~= nil and builder.inst.components ~= nil and builder.inst.components.inventory or nil
    local max_axes, count = FindMaxLevelShadowBattleaxes(inventory, needed)
    if count >= needed then
        ingredients.shadow_battleaxe = max_axes
    end
    return ingredients
end

local function IsLifeStealTarget(target)
    if target == nil or (target.IsValid ~= nil and not target:IsValid()) then
        return false
    end
    if target.components == nil or target.components.combat == nil then
        return false
    end
    if target.components.health ~= nil and target.components.health:IsDead() then
        return false
    end
    if target.HasTag ~= nil and target:HasTag("lifedrainable") then
        return true
    end
    local non_lifeform = NON_LIFEFORM_TARGET_TAGS or FALLBACK_NON_LIFEFORM_TAGS
    if target.HasOneOfTags ~= nil then
        return not target:HasOneOfTags(non_lifeform)
    end
    if target.HasAnyTag ~= nil then
        return not target:HasAnyTag(non_lifeform)
    end
    if target.HasTag ~= nil then
        for _, tag in ipairs(non_lifeform) do
            if target:HasTag(tag) then
                return false
            end
        end
    end
    return true
end

local function ApplyLifeSteal(weapon, owner, target)
    if owner == nil or (owner.IsValid ~= nil and not owner:IsValid()) then
        return false
    end
    local health = owner.components ~= nil and owner.components.health or nil
    if health == nil or health:IsDead() or not health:IsHurt() then
        return false
    end
    if not IsLifeStealTarget(target) then
        return false
    end
    health:DoDelta(UPGRADED_HEAL_AMOUNT, false, weapon ~= nil and weapon.prefab or UPGRADED_PREFAB)
    return true
end

return {
    UPGRADED_PREFAB = UPGRADED_PREFAB,
    UPGRADED_PLANAR_DAMAGE = UPGRADED_PLANAR_DAMAGE,
    UPGRADED_HEAL_AMOUNT = UPGRADED_HEAL_AMOUNT,
    UPGRADED_ALIGNMENT_BONUS = UPGRADED_ALIGNMENT_BONUS,
    MAX_SHADOW_BATTLEAXE_TAG = MAX_SHADOW_BATTLEAXE_TAG,
    FAIL_REASON = FAIL_REASON,
    GetShadowBattleaxeMaxLevel = GetShadowBattleaxeMaxLevel,
    IsMaxLevelShadowBattleaxe = IsMaxLevelShadowBattleaxe,
    SyncShadowBattleaxeTag = SyncShadowBattleaxeTag,
    FindMaxLevelShadowBattleaxes = FindMaxLevelShadowBattleaxes,
    CanBuild = CanBuild,
    PatchIngredients = PatchIngredients,
    IsLifeStealTarget = IsLifeStealTarget,
    ApplyLifeSteal = ApplyLifeSteal,
}
