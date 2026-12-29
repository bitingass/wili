-- Two contours follow the victim. Their local colour bands all share the
-- same pose and pulse, with no third outline or networked copies.
local SHADOW = { x = .090, y = .022 }
local MOON = { x = -.127, y = .096 }
-- Hold each tint for several ticks so it reads even in warm ambient light.
local PEARL = {
    {163, 234, 255}, {173, 206, 255}, {213, 191, 255},
    {255, 191, 232}, {174, 248, 235},
}
local STROKES = {
    -- Each group runs from the displaced outer edge back towards the body.
    -- Small differences in x/y coverage taper the accents around the pose.
    { side=SHADOW, x=1,    y=1,    rgb={ 15, 10, 15}, grain=.028 },
    { side=SHADOW, x=.65,  y=.70,  rgb={134, 35, 27}, grain=.064 },
    { side=SHADOW, x=.45,  y=.54,  rgb={ 23, 12, 17}, grain=.032 },
    { side=MOON,   x=1,    y=1,    rgb={159,167,183}, grain=.030 },
    { side=MOON,   x=.966, y=.963, rgb={245,252,255}, grain=.025 },
    { side=MOON,   x=.69,  y=.71,  rgb=PEARL,         grain=.030 },
    { side=MOON,   x=.37,  y=.37,  rgb={248,250,255}, grain=.025 },
}

-- Keep the four-tick shock. Let the second split open and settle before
-- the short reverse and fade. Only horizontal separation changes sign.
local BEATS = {
    -- split, lift, opacity, pearl colour
    {  .57, .45, .94, 1 },
    { 1.00, 1.0, 1.0, 1 },
    {  .87, .92, 1.0, 1 },
    { -.43, .48, .91, 2 },
    {  .62, .60, .95, 2 },
    {  .91, .85, 1.0, 2 },
    {  .96, .95, 1.0, 3 },
    {  .91, .96, .99, 3 },
    {  .82, .90, .97, 3 },
    {  .70, .78, .93, 4 },
    {  .49, .58, .83, 4 },
    { -.24, .32, .62, 4 },
    {  .14, .16, .38, 5 },
    {  .06, .06, .16, 5 },
}

local function MakeStroke(source, build, bank, index)
    local fx = CreateEntity()
    fx.entity:AddTransform()
    fx.entity:AddAnimState()
    fx.entity:SetCanSleep(false)
    fx:AddTag("FX")
    fx:AddTag("NOCLICK")
    fx.persists = false
    fx.Transform:SetFromProxy(source.GUID)
    fx.Transform:SetScale(source.Transform:GetScale())
    local anim = fx.AnimState
    anim:SetBank(bank)
    anim:SetBuild(build)
    -- The victim must mask the interior of every displaced silhouette.
    -- World-space offsets alone can sort a full copy in front of its owner.
    -- Keep the billboard upright, above ground shadows and below actors.
    anim:SetLayer(LAYER_WORLD_BACKGROUND)
    anim:SetSortOrder(3)
    anim:SetFinalOffset(index - #STROKES - 1)
    if STROKES[index].side == MOON then anim:SetLightOverride(1) end
    return fx
end

local function Stop(inst)
    if inst._pulse then
        inst._pulse:Cancel()
        inst._pulse = nil
    end
    if inst._inks then
        for _, fx in ipairs(inst._inks) do
            if fx:IsValid() then fx:Remove() end
        end
        inst._inks = nil
    end
end

local function ReadPose(inst)
    local victim = inst._victim:value()
    if victim and victim:IsValid() and victim.Transform and victim.AnimState then
        local anim = victim.AnimState
        local clip = anim:GetCurrentAnimationHash()
        if clip and clip ~= 0 and anim:GetBankHash() == inst._bank:value()
                and anim:GetBuild() == inst._build:value() then
            inst._x, inst._y, inst._z = victim.Transform:GetWorldPosition()
            inst._rot = victim.Transform:GetRotation()
            inst._pose, inst._index = clip, anim:GetCurrentAnimationFrame()
            return victim
        end
    end
    -- Keep the last valid pose if the death state removed or replaced its owner.
    return inst
end

local function Draw(inst)
    inst._age = inst._age + 1
    local beat = BEATS[inst._age]
    if not beat then
        Stop(inst)
        return
    end
    local source = ReadPose(inst)
    if not inst._inks then
        local _, lo, _, hi
        if source ~= inst then _, lo, _, hi = source.AnimState:GetVisualBB() end
        local h = lo and hi and hi - lo or 0
        inst._size = math.clamp(h > 0 and h or 1.75, 1.10, 3.05)
        inst._inks = {}
        for i = 1, #STROKES do
            inst._inks[i] = MakeStroke(source, inst._build:value(), inst._bank:value(), i)
        end
    end
    -- Some kills instantly remove or fade the body. Without an opaque mask,
    -- limit all seven passes together to a faint echo rather than a white fill.
    local cover = 0
    if source ~= inst and source.entity:IsVisible() and source.AnimState:GetLayer() == LAYER_WORLD then
        local _, _, _, alpha = source.AnimState:GetMultColour()
        cover = math.clamp(alpha, 0, 1)
    end
    local visibility = .04 + .96 * cover * cover
    local right = TheCamera:GetRightVec()
    for i, fx in ipairs(inst._inks) do
        local stroke, anim = STROKES[i], fx.AnimState
        local split = stroke.side.x * stroke.x * beat[1] * inst._size
        local dx, dy, dz = right.x * split, stroke.side.y * stroke.y * beat[2] * inst._size, right.z * split
        fx.Transform:SetPosition(inst._x + dx, inst._y + dy, inst._z + dz)
        fx.Transform:SetRotation(inst._rot)
        -- Sort the bands together, independently of the direction of the split.
        anim:SetSortWorldOffset(-dx, -dy, -dz)
        if inst._pose ~= inst._lastclip then
            anim:PlayAnimation(inst._pose)
            anim:Pause()
        end
        anim:SetFrame(inst._index)
        anim:MakeFacingDirty()
        if inst._age == 1 or stroke.rgb == PEARL then
            local rgb = stroke.rgb == PEARL and PEARL[beat[4]] or stroke.rgb
            anim:SetAddColour(rgb[1]/255, rgb[2]/255, rgb[3]/255, 0)
        end
        -- Preserve the colour bands through the second split, then let the
        -- inner passes disappear first when the edges become subpixel.
        local opacity = beat[3]
        if inst._age >= 12 and stroke.x < 1 then opacity = opacity * opacity end
        anim:SetMultColour(stroke.grain, stroke.grain, stroke.grain, opacity * visibility)
    end
    inst._lastclip = inst._pose
end

local function Start(inst)
    inst._queued = nil
    if inst._age or inst._clip:value() == 0 or inst._build:value() == "" then return end
    inst._age = 0
    inst._x, inst._y, inst._z = inst.Transform:GetWorldPosition()
    inst._rot = inst.Transform:GetRotation()
    inst._pose, inst._index = inst._clip:value(), inst._frame:value()
    Draw(inst)
    inst._pulse = inst:DoPeriodicTask(FRAMES, Draw, FRAMES)
end

local function Queue(inst)
    if not inst._queued and not inst._age then
        inst._queued = inst:DoTaskInTime(0, Start)
    end
end

local function Release(inst, hit)
    inst.Transform:SetPosition(hit.x, hit.y, hit.z)
    inst.Transform:SetRotation(hit.rotation)
    inst.Transform:SetScale(hit.sx, hit.sy, hit.sz)
    if hit.victim:IsValid() and hit.victim.Network then inst._victim:set(hit.victim) end
    inst._build:set(hit.build)
    inst._bank:set(hit.bank)
    inst._frame:set(hit.frame)
    inst._clip:set(hit.clip)
    if not TheNet:IsDedicated() then Queue(inst) end
end

local function fn()
    local inst = CreateEntity()
    inst.entity:AddTransform()
    inst.entity:AddNetwork()
    inst.Transform:SetFourFaced()
    inst:AddTag("FX")
    inst:AddTag("NOCLICK")
    inst:AddTag("nointerpolate")
    inst.persists = false
    inst._victim = net_entity(inst.GUID, "wili_soul_release.victim")
    inst._build = net_string(inst.GUID, "wili_soul_release.build")
    inst._bank = net_hash(inst.GUID, "wili_soul_release.bank")
    inst._frame = net_ushortint(inst.GUID, "wili_soul_release.frame")
    inst._clip = net_hash(inst.GUID, "wili_soul_release.clip", "wilisoulready")
    inst.entity:SetPristine()
    if not TheNet:IsDedicated() then inst:ListenForEvent("onremove", Stop) end
    if not TheWorld.ismastersim then
        inst:ListenForEvent("wilisoulready", Queue)
        Queue(inst)
        return inst
    end
    inst.Release = Release
    inst:DoTaskInTime(1, inst.Remove)
    return inst
end

return Prefab("wili_soul_release", fn)
