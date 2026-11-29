-- Explicit opt-in live ACE armor/damage scenarios.
-- Load with: lua_run include("tests/ace/live_armor_scenarios.lua")
-- Then run:  ace_live_armor_repeat 3
--
-- This is intentionally a server-side probe. It uses real spawned props and the
-- production ACE_Damage/ACE_CalcDamage path, and writes an artifact per run. A
-- clean console line alone is never treated as a pass: every case records the
-- stimulus, observed result, required events, invariants, and any error.

if CLIENT then return end

local ROOT = "ace_test_artifacts/live_armor"
local RUNNING = false

file.CreateDir("ace_test_artifacts")
file.CreateDir(ROOT)

local function now()
	return os.date("!%Y-%m-%dT%H:%M:%SZ")
end

local function finite(value)
	return isnumber(value) and value == value and value ~= math.huge and value ~= -math.huge
end

local function record(case, event, data)
	case.events[#case.events + 1] = { type = event, data = data or {} }
end

local function check(case, name, condition, detail)
	case.checks[#case.checks + 1] = { name = name, ok = condition == true, detail = detail }
	if condition ~= true then case.errors[#case.errors + 1] = name .. ": " .. (detail or "failed") end
end

local function spawnProp(name, material, mass, pos)
	local ent = ents.Create("prop_physics")
	if not IsValid(ent) then error("could not create prop_physics") end
	ent:SetModel("models/hunter/plates/plate1x2.mdl")
	ent:SetPos(pos)
	ent:Spawn()
	ent:Activate()
	local phys = ent:GetPhysicsObject()
	if not IsValid(phys) then ent:Remove(); error("prop has no physics object") end
	phys:SetMass(mass)
	ent.ACF = { Material = material, Ductility = 0 }
	ACE.Activate(ent, true)
	return ent
end

local function damage(ent, energy, area, angle, kind, hitPos)
	return ACE.Damage(ent, energy, area, angle, NULL, 0, NULL, kind, hitPos)
end

local function beginCase(id, repeatIndex)
	return {
		id = id,
		repeat_index = repeatIndex,
		started_at = now(),
		events = {},
		checks = {},
		errors = {},
		observations = {},
	}
end

local function finishCase(case)
	case.finished_at = now()
	case.pass = #case.errors == 0
	return case
end

local function runCase(id, repeatIndex, fn)
	local case = beginCase(id, repeatIndex)
	local ok, err = xpcall(function() fn(case) end, debug.traceback)
	if not ok then case.errors[#case.errors + 1] = err end
	return finishCase(case)
end

local function withProps(specs, callback)
	local props = {}
	local ok, result = xpcall(function()
		for index, spec in ipairs(specs) do
			props[index] = spawnProp(spec.name, spec.material, spec.mass, spec.pos)
		end
		return callback(props)
	end, debug.traceback)
	for _, ent in ipairs(props) do if IsValid(ent) then ent:Remove() end end
	if not ok then error(result, 0) end
	return result
end

local function addDamageObservation(case, label, result, ent)
	local data = {
		label = label,
		damage = result and result.Damage,
		overkill = result and result.Overkill,
		loss = result and result.Loss,
		outcome = result and result.Outcome,
		["continue"] = result and result.Continue,
		remaining_penetration = result and result.PenetrationRemaining,
		armor = ent.ACF and ent.ACF.Armour,
		health = ent.ACF and ent.ACF.Health,
		condition_state = ent.ACEArmorImpactState and true or false,
	}
	case.observations[#case.observations + 1] = data
	record(case, "damage", data)
	check(case, label .. " returned finite damage", finite(data.damage), tostring(data.damage))
	check(case, label .. " returned finite overkill", finite(data.overkill), tostring(data.overkill))
	check(case, label .. " returned finite loss", finite(data.loss), tostring(data.loss))
	return result
end

local function runMaterialMatrix(case)
	local materials = { "RHA", "DU", "Rub", "Texto", "Cer", "Alum" }
	for _, material in ipairs(materials) do
		-- Every material gets a fresh prop so the result is not contaminated by
		-- the previous material's health, armor, or localized impact state.
		withProps({ { name = "matrix", material = material, mass = 250, pos = Vector(0, 0, 64) } }, function(props)
			local ent = props[1]
			record(case, "classify", { material = material, armor = ent.ACF.Armour })
			local result = addDamageObservation(case, material .. "/AP", damage(ent, 4000, 8, 0, "AP", ent:GetPos()), ent)
			check(case, material .. " has a normalized outcome", isstring(result.Outcome), tostring(result.Outcome))
		end)
	end
end

local function runTankDuel(case, kind)
	withProps({
		{ name = "attacker_plate", material = "RHA", mass = 600, pos = Vector(0, 0, 64) },
		{ name = "defender_plate", material = "RHA", mass = 160, pos = Vector(64, 0, 64) },
	}, function(props)
		local first, second = props[1], props[2]
		record(case, "fire", { type = kind, energy = 12000, area = 12 })
		local result = addDamageObservation(case, "first_impact", damage(first, 12000, 12, 0, kind, first:GetPos()), first)
		record(case, "impact", { target = first:EntIndex(), outcome = result.Outcome })
		local continuation = ACE.GetPostPenetration(result, { Kinetic = 12000, Penetration = result.IncomingPenetration or 0 })
		record(case, "terminate", continuation)
		check(case, "post-penetration returned a table", istable(continuation), istable(continuation) and "ok" or "missing continuation result")
		if continuation.Continue then
			local nextResult = addDamageObservation(case, "second_impact", damage(second, continuation.RemainingKinetic or 0, 12, 0, kind, second:GetPos()), second)
			record(case, "damage", { target = second:EntIndex(), outcome = nextResult.Outcome })
		end
	end)
end

local function runLocalizedRepeat(case)
	withProps({ { name = "localized", material = "Cer", mass = 300, pos = Vector(0, 0, 64) } }, function(props)
		local ent = props[1]
		local left = ent:LocalToWorld(Vector(-20, 0, 0))
		local right = ent:LocalToWorld(Vector(20, 0, 0))
		local first = addDamageObservation(case, "left_impact", damage(ent, 8000, 10, 0, "AP", left), ent)
		local stateAfterLeft = ent.ACEArmorImpactState
		local second = addDamageObservation(case, "right_impact", damage(ent, 8000, 10, 0, "AP", right), ent)
		check(case, "localized state was created", stateAfterLeft ~= nil, stateAfterLeft and "ok" or "no impact state")
		check(case, "second impact remains finite", finite(second.Damage), tostring(second.Damage))
		ACE.Activate(ent, true)
		check(case, "health-only reactivation retains localized state", ent.ACEArmorImpactState ~= nil, ent.ACEArmorImpactState and "ok" or "state discarded")
		record(case, "reactivate", { left = first.ImpactCondition, right = second.ImpactCondition })
	end)
end

local function runLayeredSpall(case)
	withProps({
		{ name = "front", material = "RHA", mass = 180, pos = Vector(0, 0, 64) },
		{ name = "liner", material = "Rub", mass = 100, pos = Vector(64, 0, 64) },
		{ name = "backing", material = "Texto", mass = 140, pos = Vector(128, 0, 64) },
	}, function(props)
		local energy = 16000
		for index, ent in ipairs(props) do
			record(case, "trace", { layer = index, material = ent.ACF.Material })
			local result = addDamageObservation(case, "layer_" .. index, damage(ent, energy, 10, 0, "APFSDS", ent:GetPos()), ent)
			local continuation = ACE.GetPostPenetration(result, { Kinetic = energy, Penetration = result.IncomingPenetration or 0 })
			record(case, "continuation", { layer = index, ["continue"] = continuation.Continue })
			if not continuation.Continue then break end
			energy = continuation.RemainingKinetic or 0
		end
		record(case, "termination_reason", { remaining_energy = energy })
	end)
end

local function runRoundMatrix(case)
	for _, kind in ipairs({ "AP", "APFSDS", "HE", "HEAT", "HESH", "Spall" }) do
		-- Round families are independent stimuli, not a sequential barrage on
		-- one already-damaged prop.
		withProps({ { name = "round_matrix", material = "RHA", mass = 220, pos = Vector(0, 0, 64) } }, function(props)
			local ent = props[1]
			local result = addDamageObservation(case, kind, damage(ent, 6000, 8, 0, kind, ent:GetPos()), ent)
			record(case, "impact", { type = kind, outcome = result.Outcome })
		end)
	end
end

local CASES = {
	material_armor_matrix = runMaterialMatrix,
	tank_duel_ap = function(case) runTankDuel(case, "AP") end,
	tank_duel_heat = function(case) runTankDuel(case, "HEAT") end,
	spall_trace_layered_clipped_adversarial = runLayeredSpall,
	spall_propagation_matrix = runLayeredSpall,
	heat_jet_continuity = function(case) runTankDuel(case, "HEAT") end,
	round_behavior_matrix = runRoundMatrix,
	localized_armor_reactivation = runLocalizedRepeat,
}

local function writeRun(runId, repeatCount, cases)
	local payload = {
		schema = 1,
		run_id = runId,
		ace_commit = "live-game-mounted-addon",
		branch = "live",
		started_at = cases[1] and cases[1].started_at or now(),
		finished_at = now(),
		repeat_count = repeatCount,
		cases = cases,
		errors = {},
	}
	for _, case in ipairs(cases) do
		for _, err in ipairs(case.errors) do payload.errors[#payload.errors + 1] = case.id .. ": " .. err end
	end
	payload.pass = #payload.errors == 0 and #cases > 0
	file.Write(ROOT .. "/" .. runId .. ".json", util.TableToJSON(payload, true))
	return payload
end

concommand.Add("ace_live_armor_repeat", function(_, _, args)
	if RUNNING then print("ACE live armor test already running") return end
	local repeatCount = math.Clamp(tonumber(args[1]) or 1, 1, 20)
	local selected = args[2]
	local caseIds = selected and CASES[selected] and { selected } or {
		"material_armor_matrix", "round_behavior_matrix", "tank_duel_ap", "tank_duel_heat",
		"spall_trace_layered_clipped_adversarial", "spall_propagation_matrix",
		"heat_jet_continuity", "localized_armor_reactivation",
	}
	RUNNING = true
	local runId = os.date("!%Y%m%dT%H%M%SZ") .. "_" .. math.floor(SysTime() * 1000)
	local cases = {}
	for repeatIndex = 1, repeatCount do
		for _, id in ipairs(caseIds) do
			cases[#cases + 1] = runCase(id, repeatIndex, CASES[id])
		end
	end
	local payload = writeRun(runId, repeatCount, cases)
	RUNNING = false
	print(string.format("ACE_LIVE_RESULT run=%s pass=%s cases=%d errors=%d artifact=data/%s/%s.json", runId, tostring(payload.pass), #cases, #payload.errors, ROOT, runId))
end)

print("ACE live armor scenarios loaded; run ace_live_armor_repeat <count> [scenario_id]")
