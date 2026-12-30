-- Wili's refusal of follower items and protection from loose monkey tokens.
local Silence = require "wili_silence"
local M = {}

local function follower_hat(item)
    return item and (item.prefab == "polly_rogershat" or item.prefab == "salty_doghat")
end

local function hint(inst)
    if not inst.components.inventory.isloading then
        Silence.SayGameplayHint(inst, GetString(inst, "ANNOUNCE_WILI_NO_FOLLOWERS"))
    end
end

local function refuse(inst, item)
    if inst.components.inventory:DropItem(item, true) then hint(inst) end
end

local function on_item_get(inst, data)
    local item = data and data.item
    if item and (item.prefab == "chester_eyebone" or item.prefab == "hutch_fishbowl" or follower_hat(item)) then
        refuse(inst, item)
    end
end

-- Both the action picker and the server check this before auto-equipping
-- a ground item, replacing an existing hat or spawning a follower.
local function restrict(equippable)
    if not equippable then return end
    local original = equippable.IsRestricted
    function equippable:IsRestricted(target, ...)
        if target and target.prefab == "wili" then return true end
        return original(self, target, ...)
    end
end

function M.hat(inst)
    if TheWorld.ismastersim then restrict(inst.components.equippable) end
    if inst.replica.equippable then
        restrict(inst.replica.equippable)
    elseif not TheWorld.ismastersim then
        -- Remote clients build the replica when the initial tags arrive.
        local replicated = inst.OnEntityReplicated
        function inst:OnEntityReplicated(...)
            if replicated then replicated(self, ...) end
            restrict(self.replica.equippable)
        end
    end
end

function M.install(inst)
    if not TheWorld.ismastersim or inst.prefab ~= "wili" then return end
    local inventory = inst.components.inventory
    if not inventory then return end
    inst:ListenForEvent("itemget", on_item_get)

    -- Direct equips bypass itemget. Load and crafting can supply a new,
    -- ownerless item and ignore a failed equip, so land it at Wili's feet.
    local equip = inventory.Equip
    function inventory:Equip(item, ...)
        if not follower_hat(item) then return equip(self, item, ...) end
        if item:IsValid() and item.components.inventoryitem then
            local owner = item.components.inventoryitem:GetGrandOwner()
            if not owner or owner == inst then refuse(inst, item) end
        end
        return false
    end

    -- Overflow to a backpack or cursor can skip the player's itemget event.
    local give = inventory.GiveItem
    function inventory:GiveItem(item, ...)
        if not follower_hat(item) then return give(self, item, ...) end
        local result = give(self, item, ...)
        local ii = item:IsValid() and item.components.inventoryitem
        if ii and ii:GetGrandOwner() == inst then
            refuse(inst, item)
        elseif ii and result == false and not self.ignorefull and not ii.owner then
            -- A full inventory and occupied cursor already dropped it.
            hint(inst)
        end
        return result
    end

    -- OnUpdate rechecks this even for a target inherited by a split stack.
    -- Leave deliberate pickups, previously applied curses and cures alone.
    local cursable = inst.components.cursable
    if cursable then
        local original = cursable.IsCursable
        function cursable:IsCursable(item, ...)
            if item and item.prefab == "cursed_monkey_token" then return false end
            return original(self, item, ...)
        end
    end
end

-- Skip Wili before choosing the nearest player. Preserve the native search
-- radius and AllPlayers tie order, then check only that player's eligibility.
local function closest_player(x, y, z)
    local closest, limit = nil, 10 * 10
    for _, player in ipairs(AllPlayers) do
        if player.prefab ~= "wili" and not IsEntityDeadOrGhost(player) and player.entity:IsVisible() then
            local distance = player:GetDistanceSqToPoint(x, y, z)
            if distance < limit then closest, limit = player, distance end
        end
    end
    return closest
end

local function seek_player(item)
    local curse = item.components.curseditem
    if curse.cursed_target or item.components.inventoryitem.owner or item:HasTag("INLIMBO") then return end

    local x, y, z = item.Transform:GetWorldPosition()
    local player = closest_player(x, y, z)
    local c = player and player.components
    if c and c.cursable and curse:checkplayersinventoryforspace(player)
        and c.cursable:IsCursable(item)
        and not (c.debuffable and c.debuffable:HasDebuff("spawnprotectionbuff")) then
        item.findplayertask:Cancel()
        item.findplayertask = nil
        curse.target = player
        curse.starttime = GetTime()
        curse.startpos = Vector3(x, y, z)
    end
end

function M.token(inst)
    if not TheWorld.ismastersim then return end
    -- Replace just this prefab's periodic search, keeping the native motion,
    -- attachment distance, lifespan and ownership tracking.
    function inst.components.curseditem:lookforplayer()
        if inst.findplayertask then inst.findplayertask:Cancel() end
        inst.findplayertask = inst:DoPeriodicTask(1, seek_player)
    end
end

return M
