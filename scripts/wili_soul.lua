-- Combat:DoAttack sends onattackother before applying damage. Its killed event
-- arrives synchronously, but the victim can already have been removed by death.
local Soul = {}

function Soul.clear(inst)
    inst._wili_soul_hit = nil
end

local function Expire(inst, hit)
    if inst._wili_soul_hit == hit then Soul.clear(inst) end
end

function Soul.arm(inst, target)
    if not (target and target:IsValid() and target.AnimState and target.Transform) then
        return
    end
    local anim, transform = target.AnimState, target.Transform
    local build, bank, clip = anim:GetBuild(), anim:GetBankHash(), anim:GetCurrentAnimationHash()
    if not build or build == "" or not bank or bank == 0 or not clip or clip == 0 then
        return
    end
    local x, y, z = transform:GetWorldPosition()
    local sx, sy, sz = transform:GetScale()
    local hit = {
        victim = target, tick = GetTick(), build = build, bank = bank, clip = clip,
        frame = anim:GetCurrentAnimationFrame(), x = x, y = y, z = z,
        sx = sx, sy = sy, sz = sz, rotation = transform:GetRotation(),
    }
    inst._wili_soul_hit = hit
    -- Invulnerability, redirection and damage caps can leave the target alive.
    inst:DoTaskInTime(0, Expire, hit)
end

function Soul.on_killed(inst, data)
    local hit = inst._wili_soul_hit
    if hit and data and data.from_doattack and data.victim == hit.victim and hit.tick == GetTick() then
        Soul.clear(inst)
        local fx = SpawnPrefab("wili_soul_release")
        if fx then fx:Release(hit) end
    end
end

return Soul
