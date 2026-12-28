-- Attack overlays for the two Wili scimitars. The replicated edge
-- followers already identify the weapon, including on remote players.
-- Keep each build within the two atlas samplers of the standard animation shader.
local DARK_BANK = "wili_blade_dark"
local DRIVE_BANK = "wili_blade_drive"
local NEWMOON_BANK = "wili_blade_newmoon"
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
    fx.AnimState:SetBank(bank)
    fx.AnimState:SetBuild(bank)
    fx.wili_trail_bank = bank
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

-- The edge layers follow the same blade path. New moon leaves only ink,
-- and a full moon leaves only the luminous cut. Keep dormant layers for reuse.
local function AttackLayer(fx, owner, offset, clip, frame, alpha, light, bank)
    if alpha <= 0 then
        Hide(fx)
        return fx
    end
    if not (fx and fx:IsValid()) then
        fx = NewOverlay(owner, offset, bank)
    elseif fx.wili_trail_bank ~= bank then
        fx.AnimState:SetBank(bank)
        fx.AnimState:SetBuild(bank)
        fx.wili_trail_bank = bank
        fx.clip = nil
    end
    fx.AnimState:SetLightOverride(light)
    fx.AnimState:SetMultColour(1, 1, 1, alpha)
    Pose(fx, clip, frame)
    return fx
end

local function Clear(t)
    if t.shadow and t.shadow:IsValid() then
        t.shadow:Remove()
    end
    if t.edge and t.edge:IsValid() then t.edge:Remove() end
    if t.ink and t.ink:IsValid() then t.ink:Remove() end
    if t.rime and t.rime:IsValid() then t.rime:Remove() end
    t.rime = nil
    t.owner, t.shadow, t.edge, t.ink = nil, nil, nil, nil
end

-- Thin moonlight should leave gaps between the ink strokes. Avoid
-- flattening the whole cut into a single opaque midtone.
local ink_alpha = { waxing_quarter = .74, waning_half = .43, waning_quarter = .79 }

local thin_glints = { waxing_quarter = .54, waning_half = .35, waning_quarter = .49 }

local function AttackFrame(anim)
    -- The visual library uses a single timeline per move. The player's
    -- four-frame pre and the queued main clip each start counting at zero.
    if anim:IsCurrentAnimation("wili_scimitar_guard_atk") then
        return "stab", anim:GetCurrentAnimationFrame() + 4
    elseif anim:IsCurrentAnimation("wili_scimitar_guard_atk_pre") then
        return "stab", anim:GetCurrentAnimationFrame()
    elseif anim:IsCurrentAnimation("wili_scimitar_chain_atk_pre") then
        return "chain", anim:GetCurrentAnimationFrame()
    elseif anim:IsCurrentAnimation("wili_scimitar_spin_atk_pre") then
        return "sweep", anim:GetCurrentAnimationFrame()
    elseif anim:IsCurrentAnimation("wili_scimitar_spin_atk") then
        return "sweep", anim:GetCurrentAnimationFrame() + 4
    elseif anim:IsCurrentAnimation("wili_scimitar_spin_link_atk_pre") then
        -- Finish the thrust with its own edge and fire before turning.
        local i = anim:GetCurrentAnimationFrame()
        if i < 2 then return "stab", 11 + i end
        return "sweep", i - 1
    elseif anim:IsCurrentAnimation("wili_scimitar_chain_link_atk_pre") then
        local i = anim:GetCurrentAnimationFrame()
        if i < 2 then return "sweep", 10 + 2 * i end
        return "chain", i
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
        frame = math.min(19, frame)
        if frame >= 1 and frame <= 17 then
            -- The spine keeps its original window. Both thrust entries
            -- join the same main clip on tick 4.
            if attack ~= "chain" and frame <= 11 and frame >= (attack == "sweep" and 1 or 4) then
                t.shadow = AttackLayer(t.shadow, owner, 1, t.darkprefix .. "fire_" .. attack,
                    frame, 1, t.firelight, DARK_BANK)
            else
                Hide(t.shadow)
            end
            local inkbank = t.newmoon and attack == "stab" and NEWMOON_BANK or t.inkbank
            t.ink = AttackLayer(t.ink, owner, 3, t.darkprefix .. "dark_" .. attack,
                frame, t.inkalpha, .16, inkbank)
            t.edge = AttackLayer(t.edge, owner, 4, t.prefix .. attack,
                frame, t.alpha, t.light, DRIVE_BANK)
            if attack == "sweep" and t.shine and frame >= 6 and frame <= 11 then
                t.rime = AttackLayer(t.rime, owner, 5, "rime_sweep", frame, t.shine, t.light, DRIVE_BANK)
            else
                Hide(t.rime)
            end
            return
        end
    end
    Hide(t.shadow)
    Hide(t.ink)
    Hide(t.edge)
    Hide(t.rime)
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
                    t.firelight = upgraded and .16 or .08
                    t.alpha = moon_edge_alpha[phase]
                    t.darkprefix = not upgraded and phase == "new" and "silver_plain_" or t.prefix
                    t.inkbank = upgraded and DRIVE_BANK or DARK_BANK
                    t.newmoon = upgraded and phase == "new"
                    t.shine = thin_glints[phase]
                    t.inkalpha = ink_alpha[phase] or (1 - t.alpha^2)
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
