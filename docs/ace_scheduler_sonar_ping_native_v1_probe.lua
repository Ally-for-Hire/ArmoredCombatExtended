if not SERVER then return end

-- The harness injects uniquely named copies at the Lua root so an older mounted addon copy
-- cannot shadow the production modules under the same include path.
include("acf/server/ace_scheduler_probe_core_v1.lua")
include("acf/server/ace_sonar_scheduler_probe_v1.lua")

local DIR = "ace_scheduler_sonar_ping_runtime_probe_v1"
local result = { schema = 1, errors = {}, started_at = SysTime(), phases = {} }
file.CreateDir(DIR)

local function write(name, value) file.Write(DIR .. "/" .. name, value) end
local function fail(message) result.errors[#result.errors + 1] = message end
local tracked = {}
local scheduler

local function pingRecordCount()
	local count = 0
	for _, records in pairs(ACE.SonarPingExpirySchedulerState.Records) do
		for _ in pairs(records) do count = count + 1 end
	end
	return count
end

local function pingHeapCount()
	local count = 0
	for _, node in ipairs(scheduler.Heap) do
		if string.sub(node.Key, 1, #"ACE.SonarPingExpiry.") == "ACE.SonarPingExpiry." then count = count + 1 end
	end
	return count
end

local function makeBase()
	local ent = ents.Create("prop_physics")
	if not IsValid(ent) then error("could not create base entity") end
	ent:SetModel("models/props_junk/garbage_metalcan001a.mdl")
	ent:SetPos(Vector(0, 0, 0))
	ent:Spawn()
	tracked[#tracked + 1] = ent
	return ent
end

local function makeContraption(base, pingId, pingTime)
	return {
		Base = base,
		SonarPings = { [pingId] = { Time = pingTime } },
		GetACEBaseplate = function(self) return self.Base end,
	}
end

local function cleanup()
	if scheduler and scheduler.Enabled then scheduler.Disable() end
	for _, ent in ipairs(tracked) do if IsValid(ent) then ent:Remove() end end
	timer.Simple(0.2, function()
		result.post_cleanup_heap = scheduler and pingHeapCount() or -1
		result.post_cleanup_records = pingRecordCount()
		result.post_cleanup_valid_entities = 0
		for _, ent in ipairs(tracked) do if IsValid(ent) then result.post_cleanup_valid_entities = result.post_cleanup_valid_entities + 1 end end
		result.elapsed_ms = (SysTime() - result.started_at) * 1000
		result.ok = #result.errors == 0 and result.post_cleanup_heap == 0 and result.post_cleanup_records == 0 and result.post_cleanup_valid_entities == 0
		write("manifest.json", util.TableToJSON(result, true))
		write("done.txt", result.ok and "ok" or "error")
	end)
end

local function begin()
	-- ACE's addon bootstrap can replace the namespace after autorun discovery; load the
	-- opt-in adapter again at the post-load boundary before inspecting its public API.
	if not (ACE and ACE.ScheduleSonarPingExpiry) then
		include("acf/server/ace_scheduler_probe_core_v1.lua")
		include("acf/server/ace_sonar_scheduler_probe_v1.lua")
	end
	scheduler = ACE and ACE.Scheduler
	if not scheduler or not ACE.ScheduleSonarPingExpiry then fail("sonar ping adapter missing") return cleanup() end
	if scheduler.Enabled then scheduler.Disable() end

	local fallbackBase = makeBase()
	local fallback = makeContraption(fallbackBase, 7, CurTime() - 1)
	if not ACE.ScheduleSonarPingExpiry(fallback, 7, 0.1) then fail("fallback request rejected") end
	result.phases.fallback = {
		heap = pingHeapCount(),
		timers = timer.Exists("ACE_SonarPingExpiry_" .. ACE.SonarPingExpirySchedulerState.Records[fallback][7].Id),
	}
	if result.phases.fallback.heap ~= 0 or not result.phases.fallback.timers then fail("fallback did not use timer path") end

	timer.Simple(0.18, function()
		result.phases.fallback_after_due = { records = pingRecordCount(), ping_present = fallback.SonarPings[7] ~= nil }
		if result.phases.fallback_after_due.records ~= 0 or result.phases.fallback_after_due.ping_present then fail("fallback did not expire stale ping") end

		if not scheduler.Enable() then fail("scheduler did not enable") end
		local heapBase = makeBase()
		local heap = makeContraption(heapBase, 7, CurTime() + 1)
		if not ACE.ScheduleSonarPingExpiry(heap, 7, 0.2) then fail("heap request rejected") end
		timer.Simple(0.05, function()
			heap.SonarPings[7].Time = CurTime() - 1
			if not ACE.ScheduleSonarPingExpiry(heap, 7, 0.25) then fail("replacement request rejected") end
			local record = ACE.SonarPingExpirySchedulerState.Records[heap][7]
			result.phases.heap = {
				heap = pingHeapCount(),
				timers = timer.Exists("ACE_SonarPingExpiry_" .. record.Id),
				records = pingRecordCount(),
			}
			if result.phases.heap.heap ~= 1 or result.phases.heap.timers or result.phases.heap.records ~= 1 then fail("heap request did not coalesce or attach") end

			timer.Simple(0.4, function()
			result.phases.heap_after_due = { records = pingRecordCount(), ping_present = heap.SonarPings[7] ~= nil, heap = pingHeapCount() }
			if result.phases.heap_after_due.records ~= 0 or result.phases.heap_after_due.ping_present or result.phases.heap_after_due.heap ~= 0 then fail("heap request did not expire stale ping") end

			local toggledBase = makeBase()
			local toggled = makeContraption(toggledBase, 9, CurTime() + 10)
			if not ACE.ScheduleSonarPingExpiry(toggled, 9, 0.8) then fail("toggle request rejected") end
			if not scheduler.Disable() then fail("scheduler did not disable") end
			local disabledRecord = ACE.SonarPingExpirySchedulerState.Records[toggled][9]
			result.phases.disabled = {
				heap = pingHeapCount(),
				timer = timer.Exists("ACE_SonarPingExpiry_" .. disabledRecord.Id),
			}
			if result.phases.disabled.heap ~= 0 or not result.phases.disabled.timer then fail("disable did not restore timer fallback") end
			if not scheduler.Enable() then fail("scheduler did not re-enable") end
			local reenabledRecord = ACE.SonarPingExpirySchedulerState.Records[toggled][9]
			result.phases.reenabled = {
				heap = pingHeapCount(),
				timer = timer.Exists("ACE_SonarPingExpiry_" .. reenabledRecord.Id),
			}
			if result.phases.reenabled.heap ~= 1 or result.phases.reenabled.timer then fail("re-enable did not restore heap path") end

			timer.Simple(1, function()
				local invalidBase = makeBase()
				local invalid = makeContraption(invalidBase, 11, CurTime() - 1)
				invalidBase:Remove()
				if ACE.ScheduleSonarPingExpiry(invalid, 11, 0.1) then fail("invalid-base request accepted") end
				timer.Simple(0.25, function()
					result.phases.invalid_base = { records = pingRecordCount(), heap = pingHeapCount() }
					if result.phases.invalid_base.records ~= 0 or result.phases.invalid_base.heap ~= 0 then fail("invalid-base request retained state") end

					local scaleBase = makeBase()
					result.phases.scale = {}
					for _, count in ipairs({ 1000, 5000, 10000 }) do
						local due = CurTime() + 0.1
						local enqueueStart = SysTime()
						for pingId = 1, count do
							local scaled = makeContraption(scaleBase, count * 100000 + pingId, CurTime() - 1)
							if not ACE.ScheduleSonarPingExpiry(scaled, count * 100000 + pingId, 0.1) then fail("scale request rejected") end
						end
						local enqueueMs = (SysTime() - enqueueStart) * 1000
						local dispatchStart = SysTime()
						local stats = scheduler.Run(due)
						local dispatchMs = (SysTime() - dispatchStart) * 1000
						result.phases.scale[tostring(count)] = {
							enqueue_ms = enqueueMs,
							dispatch_ms = dispatchMs,
							ran = stats.Ran,
							heap = pingHeapCount(),
							records = pingRecordCount(),
						}
						if stats.Ran ~= count or result.phases.scale[tostring(count)].heap ~= 0 or result.phases.scale[tostring(count)].records ~= 0 then fail("scale run did not drain") end
					end
					cleanup()
				end)
			end)
			end)
		end)
	end)
end

hook.Add("Think", "ACE_SonarPingRuntimeProbeStart", function()
	if CurTime() < 2 then return end
	hook.Remove("Think", "ACE_SonarPingRuntimeProbeStart")
	local ok, err = pcall(begin)
	if not ok then fail(tostring(err)) cleanup() end
end)
