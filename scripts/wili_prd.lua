-- Per-player streaks, shared calibration. Only the server rolls.
local PRD = {}
local steps = {}

-- The nth eligible attempt succeeds with min(n * step, 1). Sum the
-- probabilities of reaching each attempt to get the mean cycle length.
-- Stop once the sum is already above the goal or the tail is negligible.
local function StepFor(rate)
    if steps[rate] then return steps[rate] end
    local goal = 1 / rate
    local lo, hi = 0, rate
    for _ = 1, 48 do
        local step = (lo + hi) * .5
        local mean, survival, attempt = 1, 1, 1
        while attempt * step < 1 and survival > 1e-15 and mean <= goal do
            survival = survival * (1 - attempt * step)
            mean = mean + survival
            attempt = attempt + 1
        end
        if mean > goal then lo = step else hi = step end
    end
    steps[rate] = (lo + hi) * .5
    return steps[rate]
end

function PRD.roll(player, key, rate)
    local streaks = player._wili_prd
    if rate <= 0 or rate >= 1 then
        if streaks then streaks[key] = nil end
        return rate >= 1
    end
    if not streaks then
        streaks = {}
        player._wili_prd = streaks
    end
    local slot = streaks[key]
    if not slot or slot.rate ~= rate then
        slot = { rate = rate, misses = 0 }
        streaks[key] = slot
    end
    local attempt = slot.misses + 1
    local chance = attempt * StepFor(rate)
    if chance >= 1 or math.random() < chance then
        slot.misses = 0
        return true
    end
    slot.misses = attempt
    return false
end

-- Keep unfinished cycles across saves and shard changes. Don't share
-- mutable tables with a snapshot or carry progress to a different rate.
local function CopyStreaks(source)
    if type(source) ~= "table" then return end
    local copy
    for _, key in ipairs({ "oneshot", "gem", "revenge" }) do
        local slot = source[key]
        if type(slot) == "table" and type(slot.rate) == "number" and slot.rate > 0 and slot.rate < 1
            and type(slot.misses) == "number" and slot.misses > 0 and slot.misses % 1 == 0 then
            copy = copy or {}
            copy[key] = { rate = slot.rate, misses = slot.misses }
        end
    end
    return copy
end

function PRD.save(player, data)
    data.wili_prd = CopyStreaks(player._wili_prd)
end

function PRD.load(player, data)
    player._wili_prd = CopyStreaks(data and data.wili_prd)
end

return PRD
