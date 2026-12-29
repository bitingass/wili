-- Both Wili's scimitar and her other blink weapons call this on the server.
local MIN_TRAVEL = 2.5
local CONTACT_MARGIN = 0.75
local SOUND_INTERVAL = 0.40
local BLINK_SOUND = "wili_blink/sfx/blink"

-- Keep the attacker on the approach side. These distances are between
-- entity origins on the ground, independent of the weapon's attack range.
local STANDOFF = 1.5
local DIST_SQ_EPSILON = 1e-6 -- avoid retriggering at diagonal boundaries
local LANDING_ANGLES = { 0, 30, -30, 60, -60 }

local function FindLanding(x, y, z, tx, tz)
    local dx, dz = x - tx, z - tz
    local dist_sq = dx * dx + dz * dz
    -- Close strikes never pull Wili outwards, even at exact overlap.
    if dist_sq <= STANDOFF * STANDOFF + DIST_SQ_EPSILON then return end

    local ratio = STANDOFF / math.sqrt(dist_sq)
    dx, dz = dx * ratio, dz * ratio
    local map = TheWorld.Map
    -- Wili can stand on water. Only change the angle for a blocked landing.
    for _, angle in ipairs(LANDING_ANGLES) do
        local c, s = math.cos(angle * DEGREES), math.sin(angle * DEGREES)
        local px, pz = tx + dx * c - dz * s, tz + dx * s + dz * c
        if map:IsPassableAtPoint(px, 0, pz, true)
            and not map:IsGroundTargetBlocked(Vector3(px, 0, pz))
            and IsTeleportingPermittedFromPointToPoint(x, y, z, px, 0, pz) then
            return px, pz, angle ~= 0
        end
    end
end

local function BlinkOnHit(weapon, owner, target)
    if not TheWorld.ismastersim or not owner or not owner:IsValid()
        or not target or not target:IsValid() then
        return false
    end

    local x, y, z = owner.Transform:GetWorldPosition()
    local tx, ty, tz = target.Transform:GetWorldPosition()
    local facing = owner.Transform:GetRotation()
    if owner.prefab == "wili" then
        local px, pz, deflected = FindLanding(x, y, z, tx, tz)
        -- An unchanged position is still a valid hit for weapon effects.
        if px == nil then return true end
        owner.Transform:SetPosition(px, 0, pz)
        if deflected then owner:FacePoint(tx, ty, tz) end
    else
        owner.Transform:SetPosition(tx, ty, tz)
    end

    -- Test the displacement for this hit, before a later swing can move the owner.
    -- A wide boss can put its centre several units from Wili even in contact.
    local dx, dz = tx - x, tz - z
    if owner.prefab ~= "wili" or dx * dx + dz * dz <= MIN_TRAVEL * MIN_TRAVEL then
        return true
    end
    local ex, ey, ez = owner.Transform:GetWorldPosition()
    dx, dz = ex - x, ez - z
    local threshold = math.max(MIN_TRAVEL, owner:GetPhysicsRadius(0) + target:GetPhysicsRadius(0) + CONTACT_MARGIN)
    if dx * dx + dz * dz <= threshold * threshold + DIST_SQ_EPSILON then
        return true
    end

    local trail = SpawnPrefab("wili_blink_trail")
    if trail then
        local is_scimitar = weapon ~= nil and (
            (weapon.HasTag ~= nil and weapon:HasTag("wili_scimitar"))
            or weapon.prefab == "scimitar"
            or weapon.prefab == "scimitar_upgraded"
        )
        trail:SetRoute(x, y, z, dx, ey - y, dz, facing, is_scimitar, weapon, owner.AnimState, owner)
    end

    local now = GetTime()
    if owner.SoundEmitter and now >= (owner._wili_next_blink_sound or 0) then
        owner._wili_next_blink_sound = now + SOUND_INTERVAL
        owner.SoundEmitter:PlaySound(BLINK_SOUND)
    end
    return true
end

return BlinkOnHit
