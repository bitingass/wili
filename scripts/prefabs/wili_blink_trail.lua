local BANK = "wili_blink_afterimage"
local Revenge = require "wili_revenge"
local assets = {
    Asset("ANIM", "anim/wili_blink_afterimage.zip"),
    Asset("ANIM", "anim/wili.zip"),
    Asset("ANIM", "anim/wili_body_fit.zip"),
    Asset("ANIM", "anim/wili_eye_anim.zip"),
    Asset("ANIM", "anim/swap_scimitar.zip"),
    Asset("ANIM", "anim/wili_eclipse_shiv.zip"),
    Asset("ANIM", "anim/wili_eclipse_shiv_awakened.zip"),
    Asset("SOUNDPACKAGE", "sound/wili_blink.fev"),
    Asset("SOUND", "sound/wili_blink_bank.fsb"),
}

-- The existing 3-bit route type is enough for both attacks and both blades.
-- Keep 1 and 2 for ordinary weapons and tagged third-party items.
local THRUST = "wili_scimitar_guard_atk"
local SWEEP = "wili_scimitar_spin_atk"
local BASE = "wili_eclipse_shiv"
local AWAKENED = "wili_eclipse_shiv_awakened"
local POSES = {
    [3] = { clip = THRUST, build = BASE },
    [4] = { clip = THRUST, build = AWAKENED },
    [5] = { clip = SWEEP, build = BASE },
    [6] = { clip = SWEEP, build = AWAKENED },
}

local function RouteKind(scimitar, weapon, anim)
    if not scimitar then return 1 end
    local prefab = weapon and weapon.prefab
    if prefab ~= "scimitar" and prefab ~= "scimitar_upgraded" then return 2 end
    local sweep = anim and (anim:IsCurrentAnimation(SWEEP) or anim:IsCurrentAnimation(SWEEP .. "_pre"))
    return (sweep and 5 or 3) + (prefab == "scimitar_upgraded" and 1 or 0)
end

local function BladeSymbol()
    -- Same surface/cave phase lookup as the held shiv, resolved once per trail.
    local state = TheWorld.state
    local cave = TheWorld:HasTag("cave")
    local phase = state[cave and "cavemoonphase" or "moonphase"]
    if phase == "full" then return "shiv_weapon_full" end
    if phase == "quarter" or phase == "half" or phase == "threequarter" then
        local waxing = state[cave and "iscavewaxingmoon" or "iswaxingmoon"]
        return (waxing and "shiv_weapon_waxing_" or "shiv_weapon_waning_") .. phase
    end
    return "shiv_weapon_new"
end

-- These silhouettes are local, short-lived drawings. Only the route is networked.
local function CreateEcho(x, y, z, facing)
    local echo = CreateEntity()
    echo.entity:AddTransform()
    echo.entity:AddAnimState()
    echo.entity:SetCanSleep(false)
    echo:AddTag("FX")
    echo:AddTag("NOCLICK")
    echo.persists = false
    echo.Transform:SetFourFaced()
    echo.Transform:SetPosition(x, y, z)
    echo.Transform:SetRotation(facing)
    return echo
end

-- Attack state tick 8 corresponds to F10, index 4 of the post-windup clip.
local HIT_FRAME = 4
local FADE = { .76, .58, .40, .24, .10 }

local function DrawPose(echo, pose, symbol, frame, opacity, head)
    local anim = echo.AnimState
    anim:SetBank("wili_body_fit")
    anim:SetBuild("wili")
    anim:Hide("HEAD_HAT")
    anim:Hide("HAIR_HAT")
    anim:Hide("HAT")
    anim:Hide("LANTERN_OVERLAY")
    anim:Hide("ARM_normal")
    anim:Show("ARM_carry")
    if pose.build then
        anim:OverrideSymbol("swap_object", pose.build, symbol)
    else
        anim:HideSymbol("swap_object")
    end
    anim:PlayAnimation(pose.clip, false)
    anim:Pause()
    anim:SetFrame(frame)
    anim:MakeFacingDirty()

    -- A fresh echo has no reliable local facing before its pose is set.
    -- Reuse the same snapshot if the engine resolves it on the next tick
    -- or the camera turns during the fade.
    local track_facing = head ~= 0 and anim.GetCurrentFacing
    local facing = track_facing and anim:GetCurrentFacing()
    if not Revenge.apply_snapshot(anim, head) then
        anim:OverrideSymbol("face", "wili_eye_anim", "face_center")
    end

    -- Tint the actual pose without spawning a second attack, bloom or hit FX.
    local age = 1
    anim:SetAddColour(.16, .25, .42, 0)
    anim:SetMultColour(.54, .59, .54, opacity * FADE[age])
    echo:DoPeriodicTask(FRAMES, function(inst)
        age = age + 1
        if FADE[age] then
            local current = track_facing and anim:GetCurrentFacing()
            if current ~= facing then
                facing = current
                Revenge.apply_snapshot(anim, head)
            end
            anim:SetMultColour(.54, .59, .54, opacity * FADE[age])
        else
            inst:Remove()
        end
    end, FRAMES)
end

local function DrawLegacy(echo, clip, opacity)
    echo.AnimState:SetBank(BANK)
    echo.AnimState:SetBuild(BANK)
    echo.AnimState:SetMultColour(1, 1, 1, opacity)
    echo:ListenForEvent("animover", echo.Remove)
    echo.AnimState:PlayAnimation(clip)
end

-- The old blink texture is a single baked figure. Reuse its original pose
-- and grip (art/tools/build_blink_afterimage.py) when the head must change.
local LEGACY_POSES = {
    [1] = { clip = "wili_scimitar_atk" },
    [2] = { clip = "wili_scimitar_atk", build = "swap_scimitar" },
}
local function DrawTrail(inst)
    inst._draw_pending = nil
    local kind = inst._kind:value()
    if kind == 0 or inst._drawn then
        return
    end
    inst._drawn = true
    local x, y, z = inst.Transform:GetWorldPosition()
    local facing = inst.Transform:GetRotation()
    local dx, dy, dz = inst._dx:value(), inst._dy:value(), inst._dz:value()
    local count = dx * dx + dz * dz >= 25 and 3 or 2
    local pose = POSES[kind]
    local symbol = pose and BladeSymbol()
    local head = inst._head:value()
    for i = 0, count - 1 do
        local along = i / count
        local echo = CreateEcho(x + along * dx, y + along * dy, z + along * dz, facing)
        local opacity = 0.60 + 0.36 * i / (count - 1)
        if pose then
            -- The earliest echo is furthest from contact, the last is F10.
            DrawPose(echo, pose, symbol, HIT_FRAME - (count - 1 - i), opacity, head)
        elseif head ~= 0 and LEGACY_POSES[kind] then
            DrawPose(echo, LEGACY_POSES[kind], "swap_spear", 9, opacity, head)
        else
            DrawLegacy(echo, kind == 2 and "blink_scimitar" or "blink", opacity)
        end
    end
end

local function QueueTrail(inst)
    if not inst._draw_pending and not inst._drawn then
        inst._draw_pending = inst:DoTaskInTime(0, DrawTrail)
    end
end

local function SetRoute(inst, x, y, z, dx, dy, dz, facing, scimitar, weapon, anim, owner)
    inst.Transform:SetPosition(x, y, z)
    inst.Transform:SetRotation(facing)
    inst._dx:set(dx)
    inst._dy:set(dy)
    inst._dz:set(dz)
    inst._head:set(Revenge.snapshot(owner))
    inst._kind:set(RouteKind(scimitar, weapon, anim))
    if not TheNet:IsDedicated() then
        QueueTrail(inst)
    end
end

local function fn()
    local inst = CreateEntity()
    inst.entity:AddTransform()
    inst.entity:AddNetwork()
    inst.Transform:SetFourFaced()
    inst:AddTag("FX")
    inst:AddTag("NOCLICK")
    inst._dx = net_float(inst.GUID, "wili_blink_trail.dx")
    inst._dy = net_float(inst.GUID, "wili_blink_trail.dy")
    inst._dz = net_float(inst.GUID, "wili_blink_trail.dz")
    inst._head = net_ushortint(inst.GUID, "wili_blink_trail.head")
    -- Zero until the origin, rotation and all offsets have been set.
    inst._kind = net_tinybyte(inst.GUID, "wili_blink_trail.kind", "wilitrailready")
    inst.entity:SetPristine()

    if not TheWorld.ismastersim then
        inst:ListenForEvent("wilitrailready", QueueTrail)
        QueueTrail(inst)
        return inst
    end

    inst.persists = false
    inst.SetRoute = SetRoute
    inst:DoTaskInTime(1, inst.Remove)
    return inst
end

return Prefab("wili_blink_trail", fn, assets)
