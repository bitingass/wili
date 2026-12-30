-- Server-side control protection, scoped to one Wili and one revenge proc.
local M = {}
local SOURCE = "wili_revenge"

-- Filter only the player's SG reaction. Entity listeners still receive attacked
-- (including the triggering hit), and actions, voluntary sleep and death pass.
local EVENTS = {
    knockback = true, repelled = true, feetslipped = true,
    yawn = true, knockedout = true, freeze = true, pinned = true,
    snared = true, startled = true, spooked = true, mindcontrolled = true,
    devoured = true, suspended = true, stun = true, stunned = true,
}

-- Some attacks enter the state directly. Use exact names, never busy/sleeping
-- tags, so a tent, bedroll, emote or another player action remains usable.
local STATES = {
    hit = true, hit_push = true, hit_spike = true, hit_darkness = true,
    electrocute = true, knockback = true, knockbacklanded = true,
    repelled = true, slip = true, startle = true,
    stun = true, stunned = true, stagger = true, dizzy = true,
    yawn = true, knockout = true, frozen = true, thaw = true,
    pinned_pre = true, pinned = true, pinned_hit = true,
    spooked = true, mindcontrolled = true, mindcontrolled_loop = true,
    suspended = true, devoured = true,
}

-- As in modmain, preserve spit-out if the triggering hit was inside a captor.
-- Knockback is what restores physics and moves the player clear in this case.
local function captured(sg)
    local name = sg.currentstate and sg.currentstate.name
    return name == "devoured" or name == "suspended"
end

local function control_event(sg, name, data)
    if name == "attacked" then
        -- Keep Wili's hit feedback, wake-up and successful parry handlers.
        return data and data.stimuli == "electric" and not data.redirected and
            not sg:HasStateTag("sleeping")
    end
    return EVENTS[name] and not (name == "knockback" and captured(sg))
end

local function control_state(sg, name)
    return STATES[name] and not ((name == "knockback" or name == "knockbacklanded") and captured(sg))
end

local function positive(_, amount) return amount > 0 end

-- Keep existing per-instance methods and inherited methods distinct. If a mod
-- wraps ours later, leave its wrapper in place and make ours a pass-through.
local function guard_method(guard, obj, key, block)
    if not obj or not obj[key] then return end
    local prev, own = obj[key], rawget(obj, key)
    local function wrapped(self, ...)
        if guard.active and (not block or block(self, ...)) then return false end
        return prev(self, ...)
    end
    obj[key] = wrapped
    guard[#guard + 1] = function()
        if obj[key] == wrapped then obj[key] = own end
    end
end

local function escape_root(inst)
    if inst.components.rooted then
        -- Shadow pillars and vines remove their own sources and effects.
        inst:PushEvent("ms_escape_rooted")
        if inst.components.rooted then inst:RemoveComponent("rooted") end
    end
end

local function on_rooted(inst)
    -- Rooted fires in the constructor, before AddSource and the source's
    -- escape listener. Never remove the component while it is being added.
    local guard = inst._wili_revenge_control
    if guard and not guard.pending then
        guard.pending = inst:DoTaskInTime(0, function(player)
            guard.pending = nil
            if guard.active then escape_root(player) end
        end)
    end
end

function M.stop(inst)
    local guard = inst._wili_revenge_control
    if not guard then return end
    inst._wili_revenge_control = nil
    guard.active = false
    inst:RemoveEventCallback("rooted", on_rooted)
    if guard.grog then guard.grog:RemoveImmunitySource(SOURCE) end
    for i = #guard, 1, -1 do
        guard[i]()
        guard[i] = nil
    end
    if guard.pending then
        guard.pending:Cancel()
        -- A root applied on the last protected tick still belongs to this proc.
        if inst:IsValid() and inst.components.health and not inst.components.health:IsDead()
                and not inst:HasTag("playerghost") then
            escape_root(inst)
        end
    end
end

function M.start(inst)
    if not TheWorld.ismastersim or inst._wili_revenge_control then return end
    local guard = { active = true }
    inst._wili_revenge_control = guard
    local sg, c = inst.sg, inst.components
    -- Cover queued events on both edges of the proc and immediate events.
    guard_method(guard, sg, "PushEvent", control_event)
    guard_method(guard, sg, "HandleEvent", control_event)
    guard_method(guard, sg, "GoToState", control_state)
    guard_method(guard, c.freezable, "AddColdness", positive)
    guard_method(guard, c.freezable, "Freeze")
    guard_method(guard, c.pinnable, "Stick")
    guard_method(guard, c.pinnable, "IsValidPinTarget")
    guard_method(guard, c.sleeper, "AddSleepiness", positive)
    guard_method(guard, c.stunnable, "Stun")
    inst:ListenForEvent("rooted", on_rooted)

    local grog = c.grogginess
    if grog then
        guard_method(guard, grog, "KnockOut")
        -- Reset before adding immunity, which also prevents subtraction.
        if grog.ResetGrogginess then grog:ResetGrogginess() end
        if grog.AddImmunitySource and grog.RemoveImmunitySource then
            guard.grog = grog
            grog:AddImmunitySource(SOURCE)
        else
            guard_method(guard, grog, "AddGrogginess", positive)
        end
    end

    -- A previous hit may already have applied a control in this same tick.
    local ice = c.freezable
    if ice then
        if ice:IsFrozen() then ice:Unfreeze()
        elseif (ice.coldness or 0) > 0 then ice:Reset() end
    end
    if c.pinnable and c.pinnable:IsStuck() then c.pinnable:Unstick() end
    escape_root(inst)
    if sg and sg.currentstate and guard.active then
        if sg.statemem.queued_post_land_state == "knockout" then
            sg.statemem.queued_post_land_state = nil
        end
        if sg.currentstate.name == "hop_pst" and sg.statemem.nextstate == "knockout" then
            sg.statemem.nextstate = "hop_pst_complete"
        end
        if STATES[sg.currentstate.name] and not captured(sg) then sg:GoToState("idle") end
    end
    if grog and guard.active then
        -- A queued knockout can set this flag before entering the SG state.
        if grog.knockedout then grog:ComeTo() end
        -- Finish the existing grogginess fade through its normal cleanup.
        -- ResetGrogginess alone leaves its speed multiplier for several ticks.
        if (grog.isgroggy or grog.speedmod) and grog.OnUpdate and grog.wearoffduration then
            grog:OnUpdate(grog.wearoffduration)
        end
    end
end

return M
