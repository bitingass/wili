-- Attack overlays for the two Wili scimitars. The replicated edge
-- followers already identify the weapon, including on remote players.
local BANK = "wili_blade_trail"
-- Keep each build within the two atlas samplers of the standard animation shader.
local DARK_BANK = "wili_blade_dark"
local function NewOverlay(owner, offset, bank)
    local fx = CreateEntity()
    fx.entity:AddTransform()
    fx.entity:AddAnimState()
    fx.entity:SetCanSleep(false)
    fx:AddTag("FX")
    fx:AddTag("NOCLICK")
    fx.persists = false
    fx.Transform:SetFourFaced()
    fx.entity:SetParent(owner.entity)
    fx.AnimState:SetBank(bank or BANK)
    fx.AnimState:SetBuild(bank or BANK)
    fx.AnimState:SetFinalOffset(offset)
    return fx
end

local function Pose(fx, clip, frame)
    if fx.clip ~= clip then
        fx.clip = clip
        fx.AnimState:PlayAnimation(clip)
        fx.AnimState:Pause()
    end
    fx.AnimState:SetFrame(frame)
    fx.AnimState:MakeFacingDirty()
    if not fx.visible_trail then
        fx:Show()
        fx.visible_trail = true
    end
end

local function Hide(fx)
    if fx and fx.visible_trail and fx:IsValid() then
        fx:Hide()
        fx.visible_trail = false
    end
end

-- Both layers use the same blade path. A new moon leaves only the shadow,
-- and a full moon leaves only the luminous cut. Keep dormant layers for reuse.
local function AttackLayer(fx, owner, offset, clip, frame, alpha, light, bank)
    if alpha <= 0 then
        Hide(fx)
        return fx
    end
    if not (fx and fx:IsValid()) then
        fx = NewOverlay(owner, offset, bank)
    end
    fx.AnimState:SetLightOverride(light)
    fx.AnimState:SetMultColour(1, 1, 1, alpha)
    Pose(fx, clip, frame)
    return fx
end

local function Clear(t)
    if t.slash and t.slash:IsValid() then
        t.slash:Remove()
    end
    if t.shadow and t.shadow:IsValid() then
        t.shadow:Remove()
    end
    t.owner, t.slash, t.shadow = nil, nil, nil
end

local function AttackFrame(anim)
    -- The visual library uses a single timeline per move. The player's
    -- six-frame pre and the queued main clip each start counting at zero.
    if anim:IsCurrentAnimation("wili_scimitar_guard_atk") then
        return "stab", anim:GetCurrentAnimationFrame() + 6
    elseif anim:IsCurrentAnimation("wili_scimitar_spin_atk_pre") then
        return "sweep", anim:GetCurrentAnimationFrame()
    elseif anim:IsCurrentAnimation("wili_scimitar_spin_atk") then
        return "sweep", anim:GetCurrentAnimationFrame() + 6
    end
end

local function Update(t, edge)
    local owner = edge.entity:GetParent()
    if not (owner and owner:IsValid() and owner.prefab == "wili" and owner.AnimState
            and not edge:IsAsleep() and not owner:IsAsleep() and owner.entity:IsVisible()) then
        if t.owner then Clear(t) end
        return
    end
    if t.owner ~= owner then
        if t.owner then Clear(t) end
        t.owner = owner
    end

    local anim = owner.AnimState
    local attack, frame = AttackFrame(anim)
    if attack then
        frame = math.min(24, frame)
        t.shadow = AttackLayer(t.shadow, owner, 1, t.prefix .. "dark_" .. attack,
            frame, 1 - t.alpha^2, .16, DARK_BANK)
        t.slash = AttackLayer(t.slash, owner, 2, t.prefix .. attack, frame, t.alpha, t.light)
        return
    end
    Hide(t.shadow)
    Hide(t.slash)
end

local function Attach(edge, upgraded, phases, moon_edge_alpha, moon_edge_light_for)
    edge:AddComponent("updatelooper")
    local looper = edge.components.updatelooper
    local t
    local function PostUpdate(inst)
        -- Either follower can arrive before its parent or first animation.
        -- Follow the replicated edge clip, including cave phases. Keep the
        -- last confirmed phase while a replacement clip is still in transit.
        if not t or not inst.AnimState:IsCurrentAnimation(t.held) then
            for _, phase in ipairs(phases) do
                local held = "held_a_" .. phase
                if inst.AnimState:IsCurrentAnimation(held) then
                    if not t then
                        t = { prefix = upgraded and "prism_" or "silver_" }
                        inst:ListenForEvent("onremove", function() Clear(t) end)
                    end
                    t.held = held
                    t.alpha = moon_edge_alpha[phase]
                    t.light = moon_edge_light_for(phase, upgraded)
                    break
                elseif inst.AnimState:IsCurrentAnimation("held_b_" .. phase) then
                    if t then Clear(t) end
                    looper:RemovePostUpdateFn(PostUpdate)
                    return
                end
            end
        end
        if t then Update(t, inst) end
    end
    looper:AddPostUpdateFn(PostUpdate)
end

return { Attach = Attach }
