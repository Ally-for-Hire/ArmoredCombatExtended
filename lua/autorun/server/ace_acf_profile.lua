if not SERVER then return end

ACE_ACF_Profile = ACE_ACF_Profile or {}

local Profile = ACE_ACF_Profile
local Store
local HOOK_PREFIX = "ACE_ACF_Profile."
local TANK_HEALTH_MULTIPLIER = 100
local BRIDGE_REVISION = "termination-balanced-v1-20260723"
local SESSION_ID = string.format("%d-%d", os.time(), math.floor(SysTime() * 1000000) % 1000000)
local CONTROL_FILE = "ace_acf_profile_control.json"
local ACK_FILE = "ace_acf_profile_ack.json"
local OUTPUT_DIR = "ace_acf_profiles"
local GPROFILER_INSTALL_VERSION = "v2.1.0-dirty"
local SAMPLE_HOOK = HOOK_PREFIX .. "Sample"
local NETWORK_MESSAGE = "ACE_ACF_Profile.NetBurst"
local NETWORK_ACK_MESSAGE = "ACE_ACF_Profile.NetBurstAck"

util.AddNetworkString(NETWORK_MESSAGE)
util.AddNetworkString(NETWORK_ACK_MESSAGE)

net.Receive(NETWORK_ACK_MESSAGE, function(_, player)
	local runtime = Profile.runtime
	if not runtime or runtime.scenario ~= "networking" or not runtime.fixture then return end

	local sequence = net.ReadUInt(16)
	local frame_time = net.ReadFloat()
	local real_frame_time = net.ReadFloat()
	local client_ace_marker = net.ReadBool()
	local client_acf_marker = net.ReadBool()
	local fixture = runtime.fixture
	local player_id = IsValid(player) and (player:SteamID64() or player:EntIndex()) or "unknown"
	fixture.network_clients[player_id] = true
	local marker = client_ace_marker and client_acf_marker and "mixed" or client_ace_marker and "ace" or client_acf_marker and "acf" or "unknown"
	fixture.network_client_backend_states[marker] = true
	if marker ~= runtime.backend then
		fixture.network_client_backend_mismatch = fixture.network_client_backend_mismatch + 1
	end
	fixture.network_ack_sequences[player_id] = fixture.network_ack_sequences[player_id] or {}
	if fixture.network_ack_sequences[player_id][sequence] then
		fixture.network_client_duplicates = fixture.network_client_duplicates + 1
	else
		fixture.network_ack_sequences[player_id][sequence] = true
	end
	fixture.network_client_acks = fixture.network_client_acks + 1
	fixture.network_client_frame_samples = fixture.network_client_frame_samples + 1
	fixture.network_client_frame_time_sum = fixture.network_client_frame_time_sum + math.max(0, frame_time)
	fixture.network_client_real_frame_time_sum = fixture.network_client_real_frame_time_sum + math.max(0, real_frame_time)

	local sent_at = fixture.network_pending[sequence]
	if not sent_at then
		fixture.network_client_unmatched = fixture.network_client_unmatched + 1
		return
	end

	fixture.network_client_rtt_samples = fixture.network_client_rtt_samples + 1
	fixture.network_client_rtt_sum = fixture.network_client_rtt_sum + math.max(0, SysTime() - sent_at)
end)

local EVENT_HOOKS = {

	"ACF_OnDamageEntity", "ACF_PreFireWeapon", "ACF_OnLaunchMissile", "ACF_BulletDamage",
	"cfw.contraption.created", "cfw.contraption.entityAdded", "cfw.contraption.entityRemoved",
	"cfw.contraption.split", "cfw.contraption.merged", "cfw.contraption.removed",
	"OnEntityCreated", "EntityRemoved", "EntityTakeDamage"
}

local function percentile(values, fraction)
	if #values == 0 then return 0 end
	table.sort(values)
	local index = math.max(1, math.ceil(#values * fraction))
	return values[index]
end

local function slug(value)
	return string.gsub(tostring(value), "[^%w_.-]", "_")
end

local function class_counts()
	local counts = {}
	for _, ent in ipairs(ents.GetAll()) do
		local class = ent:GetClass()
		if string.StartWith(class, "acf_") or string.StartWith(class, "ace_") then
			counts[class] = (counts[class] or 0) + 1
		end
	end
	return counts
end

local function write_result(result)
	file.CreateDir(OUTPUT_DIR)
	local id = slug(result.id or ("profile_" .. os.time()))
	local ok, encoded = pcall(util.TableToJSON, result, true)
	if ok and encoded then file.Write(OUTPUT_DIR .. "/" .. id .. ".json", encoded) end
end

local function write_ack(payload)
	file.Write(ACK_FILE, util.TableToJSON(payload, false))
end

local function mounted_backend()
	if isfunction(ACE_PerformHitResolution) then return "ace" end
	if ACF and istable(ACF.Ballistics) then return "acf" end
	return "unknown"
end

local function remove_hooks()
	hook.Remove("Tick", SAMPLE_HOOK)
	hook.Remove("ACE_BulletDamage", HOOK_PREFIX .. "TankDamage")
	hook.Remove("EntityTakeDamage", HOOK_PREFIX .. "TankEntityDamage")
	for _, event_name in ipairs(EVENT_HOOKS) do
		hook.Remove(event_name, HOOK_PREFIX .. event_name)
	end
end

local PROFILE_BULLET_CLEANUP_DELAY = 0.1

local function profile_backend_active_count(runtime)
	if runtime.backend == "acf" then
		return ACF and ACF.Ballistics and istable(ACF.Ballistics.Bullets) and table.Count(ACF.Ballistics.Bullets) or -1
	end
    return ACE and istable(ACE.Bullet) and table.Count(ACE.Bullet) or -1
end

local function profile_remove_bullet(entry)
	if entry.removed then return true end
	local ok, err = pcall(function()
		if entry.backend == "acf" then
			if not entry.bullet then error("ACF3 profile bullet handle missing") end
			if not (ACF and ACF.Ballistics and isfunction(ACF.Ballistics.RemoveBullet)) then error("no verified ACF3 profile bullet removal API") end
			ACF.Ballistics.RemoveBullet(entry.bullet)
        elseif entry.index and isfunction(ACE_RemoveBullet) then
            ACE_RemoveBullet(entry.index)
		else
			error("no verified profile bullet removal API")
		end
	end)
	if not ok then return false, err end
	entry.removed = true
	return true
end

local function profile_cleanup_bullets(runtime, force)
	local fixture = runtime.fixture
	local now = SysTime()
	for index = #fixture.profile_bullets, 1, -1 do
		local entry = fixture.profile_bullets[index]
		if force or now >= entry.remove_at then
			local ok, err = profile_remove_bullet(entry)
			if not ok then
				fixture.profile_bullet_cleanup_errors = fixture.profile_bullet_cleanup_errors + 1
				fixture.last_error = tostring(err)
			else
				table.remove(fixture.profile_bullets, index)
				fixture.profile_bullets_active = fixture.profile_bullets_active - 1
				fixture.profile_bullets_removed = fixture.profile_bullets_removed + 1
			end
		end
	end
end

local function profile_create_bullet(runtime, data)
	local result
	local ok, err = pcall(function()
		if runtime.backend == "acf" then
			if not (ACF and ACF.Ballistics and isfunction(ACF.Ballistics.CreateBullet)) then error("no verified ACF3 ballistics create API") end
			result = ACF.Ballistics.CreateBullet(data)
        elseif runtime.backend == "ace" then
            if not isfunction(ACE_CreateBullet) then error("no verified ACE ballistics create API") end
            result = ACE_CreateBullet(data)
		else
			error("unknown profile backend")
		end
	end)
	if not ok then return false, err end

	local bullet, index
	if runtime.backend == "acf" then
		bullet = result
		index = bullet and bullet.Index
    else
        index = ACE.CurBulletIndex
        bullet = ACE.Bullet and ACE.Bullet[index]
	end
	local fixture = runtime.fixture
	fixture.profile_bullets[#fixture.profile_bullets + 1] = {
		backend = runtime.backend,
		bullet = bullet,
		index = index,
		remove_at = SysTime() + PROFILE_BULLET_CLEANUP_DELAY
	}
	fixture.profile_bullets_active = fixture.profile_bullets_active + 1
	fixture.profile_bullets_peak = math.max(fixture.profile_bullets_peak, fixture.profile_bullets_active)
	return true
end

local function tank_round(runtime, from, target, side)
	local fixture = runtime.fixture
	local origin = from:GetPos()
	local destination = target:GetPos()
	local muzzle_velocity = 1200 * 39.37
	local data = { Pos = origin, Flight = (destination - origin):GetNormalized() * muzzle_velocity, Type = "AP", Id = "tank_duel_ap", Gun = from, Entity = from, Crate = from:EntIndex(), Owner = nil, ProjMass = 10, PropMass = 1, ProjArea = 10, PenArea = 10, Caliber = 10, Diameter = 10, DragCoef = 0, LimitVel = 800, Ricochet = 60, ShovePower = 0.2, KETransfert = 0.3, MuzzleVel = 1200, BoomPower = 0, Tracer = 0, Energy = { Kinetic = 50000 }, Filter = { from },
		OnEndFlight = function(_, maybe_bullet, maybe_trace) local trace = maybe_trace or maybe_bullet; runtime.events.tank_endflight = (runtime.events.tank_endflight or 0) + 1; if trace and trace.Entity == target then runtime.events.tank_endflight_target = (runtime.events.tank_endflight_target or 0) + 1 end end,
		OnPenetrated = function(_, maybe_bullet, maybe_trace) local trace = maybe_trace or maybe_bullet; runtime.events.tank_penetrated = (runtime.events.tank_penetrated or 0) + 1; if trace and trace.Entity == target then runtime.events.tank_penetrated_target = (runtime.events.tank_penetrated_target or 0) + 1; fixture["tank_penetrations_" .. side] = fixture["tank_penetrations_" .. side] + 1; fixture["tank_callback_penetrations_" .. side] = fixture["tank_callback_penetrations_" .. side] + 1 end end }
	local ok, err = profile_create_bullet(runtime, data)
	fixture["tank_shots_" .. side] = fixture["tank_shots_" .. side] + (ok and 1 or 0)
	fixture.tank_errors = fixture.tank_errors + (ok and 0 or 1)
	if not ok then fixture.last_error = tostring(err) end
	runtime.events["tank_round_" .. side] = (runtime.events["tank_round_" .. side] or 0) + 1
end

local function fixture_cleanup(runtime)
	for _, ent in ipairs(runtime.fixture_entities or {}) do
		if IsValid(ent) then ent:Remove() end
	end
	runtime.fixture_entities = {}
	if timer.Exists(HOOK_PREFIX .. "Fixture") then timer.Remove(HOOK_PREFIX .. "Fixture") end
	hook.Remove("ACE_BulletDamage", HOOK_PREFIX .. "TankDamage")
	hook.Remove("ACE_OnDamage", HOOK_PREFIX .. "TankDamageShield")
	hook.Remove("EntityTakeDamage", HOOK_PREFIX .. "TankEntityDamage")
	hook.Remove("EntityTakeDamage", HOOK_PREFIX .. "TankDamageShield")
end

local function fixture_start(runtime)
	runtime.fixture_entities = {}
	local target = ents.Create("prop_physics")
	local mover = ents.Create("prop_physics")
	if IsValid(target) then
		target:SetModel("models/hunter/plates/plate2x2.mdl")
		target:SetAngles(Angle(0, 90, 0))
		target:SetPos(Vector(256, 0, 64))
		target:Spawn()
		target:Activate()
		local phys = target:GetPhysicsObject()
		if IsValid(phys) then phys:EnableMotion(false) end
		runtime.fixture_entities[#runtime.fixture_entities + 1] = target
	end
	if IsValid(mover) then
		mover:SetModel("models/hunter/plates/plate2x2.mdl")
		mover:SetAngles(Angle(0, 90, 0))
		mover:SetPos(Vector(0, 0, 64))
		mover:Spawn()
		mover:Activate()
		local phys = mover:GetPhysicsObject()
		if IsValid(phys) then phys:EnableMotion(false) end
		 runtime.fixture_entities[#runtime.fixture_entities + 1] = mover
	end
	if runtime.scenario == "tank_duel_30s" then
		if IsValid(target) then target:SetPos(Vector(300, 0, 64)) end
		if IsValid(mover) then mover:SetPos(Vector(-300, 0, 64)) end
	end
	local function reinforce(ent)
		if not IsValid(ent) then return end
		pcall(function() if isfunction(ACF_Activate) then ACF_Activate(ent, true) end end)
		if ent.ACF and ent.ACF.MaxHealth then
			ent.ACF.MaxHealth = ent.ACF.MaxHealth * TANK_HEALTH_MULTIPLIER
			ent.ACF.Health = ent.ACF.MaxHealth
		end
	end
	reinforce(target)
	reinforce(mover)
	local mover_pos = IsValid(mover) and mover:GetPos() or vector_origin
	local target_pos = IsValid(target) and target:GetPos() or vector_origin
	local trace_a = util.TraceLine({ start = mover_pos, endpos = target_pos, filter = { mover } })
	local trace_b = util.TraceLine({ start = target_pos, endpos = mover_pos, filter = { target } })
	runtime.fixture = { target = target, mover = mover, shots = 0, errors = 0, shot_target = 100, spall_calls = 0, spall_errors = 0, drive_steps = 0, drive_target = 100, tracking_scans = 0, tracking_target = 100, network_messages = 0, network_target = 100, network_bits = 0, network_pending = {}, network_clients = {}, network_ack_sequences = {}, network_client_acks = 0, network_client_duplicates = 0, network_client_missing = 0, network_client_unmatched = 0, network_client_frame_samples = 0, network_client_frame_time_sum = 0, network_client_real_frame_time_sum = 0, network_client_rtt_samples = 0, network_client_rtt_sum = 0, tank_shots_a = 0, tank_shots_b = 0, tank_shot_target = 60, tank_errors = 0, tank_damage_a = 0, tank_damage_b = 0, tank_penetrations_a = 0, tank_penetrations_b = 0, tank_callback_penetrations_a = 0, tank_callback_penetrations_b = 0, tank_entity_damage_a = 0, tank_entity_damage_b = 0, tank_trace_a = trace_a.Entity == target and 1 or 0, tank_trace_b = trace_b.Entity == mover and 1 or 0, profile_bullets = {}, profile_bullets_active = 0, profile_bullets_peak = 0, profile_bullets_removed = 0, profile_bullet_cleanup_errors = 0, profile_bullets_zero_at_stop = 0, profile_backend_active_baseline = profile_backend_active_count(runtime), profile_backend_active_at_stop = -1, profile_backend_zero_at_stop = 0, tank_next_fire = runtime.started_at + runtime.warmup + 0.1, tank_end = runtime.started_at + runtime.warmup + (runtime.test_duration or 30) }
	runtime.events.fixture_started = 1
	runtime.fixture.network_client_backend_states = {}
	runtime.fixture.network_client_backend_mismatch = 0
	runtime.events.fixture_started_after_warmup = SysTime() - runtime.started_at
	hook.Add("ACE_BulletDamage", HOOK_PREFIX .. "TankDamage", function(activated, entity)
		if runtime.scenario ~= "tank_duel_30s" or not runtime.fixture then return end
		runtime.events.tank_damage_hook_calls = (runtime.events.tank_damage_hook_calls or 0) + 1
		if entity == runtime.fixture.target then
			runtime.fixture.tank_damage_a = runtime.fixture.tank_damage_a + 1
		elseif entity == runtime.fixture.mover then
			runtime.fixture.tank_damage_b = runtime.fixture.tank_damage_b + 1
		end
	end)
	hook.Add("ACE_OnDamage", HOOK_PREFIX .. "TankDamageShield", function(entity, energy, area, angle, inflictor, bone, gun, type, hit_res)
		if runtime.scenario ~= "tank_duel_30s" or not runtime.fixture then return end
		if entity ~= runtime.fixture.target and entity ~= runtime.fixture.mover then return end
		if entity == runtime.fixture.target then
			runtime.events.tank_ace_on_damage_a = (runtime.events.tank_ace_on_damage_a or 0) + 1
		else
			runtime.events.tank_ace_on_damage_b = (runtime.events.tank_ace_on_damage_b or 0) + 1
		end
		if hit_res then hit_res.Kill = false end
		if entity.ACF then
			entity.ACF.Health = entity.ACF.MaxHealth
			entity.ACF.Armour = entity.ACF.MaxArmour
		end
	end)
	hook.Add("EntityTakeDamage", HOOK_PREFIX .. "TankEntityDamage", function(entity)
		if runtime.scenario ~= "tank_duel_30s" or not runtime.fixture then return end
		if entity == runtime.fixture.target then
			runtime.fixture.tank_entity_damage_a = runtime.fixture.tank_entity_damage_a + 1
		elseif entity == runtime.fixture.mover then
			runtime.fixture.tank_entity_damage_b = runtime.fixture.tank_entity_damage_b + 1
		end
	end)
	hook.Add("EntityTakeDamage", HOOK_PREFIX .. "TankDamageShield", function(entity, damage)
		if runtime.scenario ~= "tank_duel_30s" or not runtime.fixture then return end
		if entity ~= runtime.fixture.target and entity ~= runtime.fixture.mover then return end
		damage:SetDamage(0)
		damage:SetDamageForce(vector_origin)
	end)
	timer.Create(HOOK_PREFIX .. "Fixture", 0.05, 0, function()
		if not Profile.active then return end
		local fixture = Profile.runtime.fixture
		if not fixture then return end
		profile_cleanup_bullets(runtime, false)
		if runtime.scenario == "tank_duel_30s" then
			local now = SysTime()
			while now >= fixture.tank_next_fire and now < fixture.tank_end do
				if IsValid(fixture.mover) and IsValid(fixture.target) then
					tank_round(runtime, fixture.mover, fixture.target, "a")
					tank_round(runtime, fixture.target, fixture.mover, "b")
				end
				fixture.tank_next_fire = fixture.tank_next_fire + 0.5
				now = SysTime()
			end
		end
		if runtime.scenario == "networking" then
			while fixture.network_messages < fixture.network_target do
				local sequence = fixture.network_messages
				net.Start(NETWORK_MESSAGE)
				net.WriteUInt(sequence, 16)
				net.WriteString("ace-acf-network-fixture")
				local _, bits = net.BytesWritten()
				fixture.network_bits = fixture.network_bits + (bits or 0)
				fixture.network_pending[sequence] = SysTime()
				net.Broadcast()
				fixture.network_messages = fixture.network_messages + 1
				runtime.events.fixture_network_message = (runtime.events.fixture_network_message or 0) + 1
			end
		end
		if (runtime.scenario == "vehicle_driving" or runtime.scenario == "driving") and IsValid(fixture.mover) then
			local phys = fixture.mover:GetPhysicsObject()
			while fixture.drive_steps < fixture.drive_target do
				if IsValid(phys) then phys:ApplyForceCenter(Vector(1200, 0, 0)) end
				fixture.drive_steps = fixture.drive_steps + 1
				runtime.events.fixture_drive_step = (runtime.events.fixture_drive_step or 0) + 1
			end
		end
		if runtime.scenario == "entity_tracking" then
			local origin = IsValid(fixture.target) and fixture.target:GetPos() or vector_origin
			while fixture.tracking_scans < fixture.tracking_target do
				runtime.events.fixture_tracking_scan = (runtime.events.fixture_tracking_scan or 0) + #ents.FindInSphere(origin, 512)
				fixture.tracking_scans = fixture.tracking_scans + 1
			end
		end
		if runtime.scenario == "shooting" or runtime.scenario == "rounds" or runtime.scenario == "spall" or runtime.scenario == "mixed_combat" then
			local origin = IsValid(fixture.mover) and fixture.mover:GetPos() or Vector(0, 0, 64)
			local destination = IsValid(fixture.target) and fixture.target:GetPos() or Vector(256, 0, 64)
			while fixture.shots + fixture.errors < fixture.shot_target do
				local data = { Pos = origin, Flight = (destination - origin):GetNormalized() * 1200, Type = "AP", Id = "fixture_ap", Gun = fixture.mover, Entity = fixture.mover, Crate = fixture.mover:EntIndex(), Owner = nil, ProjMass = 1, PropMass = 1, ProjArea = 1, PenArea = 10, Caliber = 10, Diameter = 10, DragCoef = 0, LimitVel = 100, Ricochet = 60, ShovePower = 0.2, KETransfert = 0.3, MuzzleVel = 1200, BoomPower = 0, Tracer = 0, Energy = { Kinetic = 50000 }, Filter = { fixture.mover } }
				local ok, err = profile_create_bullet(runtime, data)
				if ok then fixture.shots = fixture.shots + 1 else fixture.errors = fixture.errors + 1; fixture.last_error = tostring(err) end
				runtime.events.fixture_round_attempt = (runtime.events.fixture_round_attempt or 0) + 1
			end
			if runtime.scenario == "spall" and fixture.spall_calls == 0 then
				local spall_ok, spall_err = pcall(function()
					if ACF and ACF.Ballistics and isfunction(ACF.Ballistics.DoSpall) then
						ACF.Ballistics.DoSpall({ Energy = { Kinetic = 500 }, ProjArea = 1, Flight = (destination - origin):GetNormalized() * 1200, Filter = { fixture.mover }, Entity = fixture.mover, Owner = nil, Gun = fixture.mover }, { HitPos = destination, Entity = fixture.target, HitNormal = Vector(-1, 0, 0) }, { Damage = 1, Kill = true, Overkill = 1, Loss = 0.2 }, 1200)
					elseif isfunction(ACF_Spall) then
						ACF_Spall(destination, (destination - origin):GetNormalized() * 1200, { fixture.mover, fixture.target }, 500, 3.1, 20, nil, "RHA")
					else
						error("no verified spall API")
					end
				end)
				if spall_ok then fixture.spall_calls = fixture.spall_calls + 1 else fixture.spall_errors = fixture.spall_errors + 1; fixture.last_error = tostring(spall_err) end
				runtime.events.fixture_spall_call = (runtime.events.fixture_spall_call or 0) + 1
			end
		end
	end)
end

local function summarize_functions()
	local data = GProfiler and GProfiler.Functions and GProfiler.Functions.ProfileData
	if not istable(data) then return nil end
	local rows = {}
	for _, entry in pairs(data) do
		if istable(entry) then rows[#rows + 1] = {
			name = entry.name or "Unknown", source = entry.source or "", lines = entry.lines or "0 - 0",
			calls = entry.calls or 0, time = entry.time or 0, average = entry.average or 0
		} end
	end
	table.sort(rows, function(a, b) return a.time > b.time end)
	while #rows > 25 do rows[#rows] = nil end
	return rows
end

local function summarize_hooks()
	local data = GProfiler and GProfiler.Hooks and GProfiler.Hooks.ProfileData
	if not istable(data) then return nil end
	local rows = {}
	for _, entry in pairs(data) do
		if istable(entry) and (entry.c or 0) > 0 then rows[#rows + 1] = {
			hook = entry.h or "", receiver = entry.r or "", source = entry.Source or "",
			calls = entry.c or 0, time = entry.t or 0, average = (entry.t or 0) / math.max(entry.c or 1, 1)
		} end
	end
	table.sort(rows, function(a, b) return a.time > b.time end)
	while #rows > 25 do rows[#rows] = nil end
	return rows
end

local function summarize_timers()
	local timers = GProfiler and GProfiler.Timers
	if not timers then return nil end
	local rows = {}
	for kind, data in pairs({ Simple = timers.Simple or {}, Create = timers.Create or {} }) do
		for name, entry in pairs(data) do
			rows[#rows + 1] = { kind = kind, name = tostring(name), source = entry.Source or "",
				calls = entry.Count or 0, time = entry.TotalTime or 0, longest = entry.LongestTime or 0,
				average = entry.AverageTime or 0 }
		end
	end
	table.sort(rows, function(a, b) return a.time > b.time end)
	while #rows > 25 do rows[#rows] = nil end
	return rows
end

local function stop(reason)
	if not Profile.active then return false end
	remove_hooks()
	if Profile.runtime.fixture then
		profile_cleanup_bullets(Profile.runtime, true)
		local fixture = Profile.runtime.fixture
		fixture.profile_bullets_zero_at_stop = fixture.profile_bullets_active == 0 and 1 or 0
		fixture.profile_backend_active_at_stop = profile_backend_active_count(Profile.runtime)
		fixture.profile_backend_zero_at_stop = fixture.profile_backend_active_at_stop == 0 and 1 or 0
		if Profile.runtime.scenario == "networking" then
			for _, sequences in pairs(fixture.network_ack_sequences) do
				for sequence = 0, fixture.network_messages - 1 do
					if not sequences[sequence] then fixture.network_client_missing = fixture.network_client_missing + 1 end
				end
			end
		end
	end
	fixture_cleanup(Profile.runtime)
	if timer.Exists(HOOK_PREFIX .. "AutoStop") then timer.Remove(HOOK_PREFIX .. "AutoStop") end

	local runtime = Profile.runtime
	local function_profiler = GProfiler and GProfiler.Profilers and GProfiler.Profilers.Get("Functions")
	if runtime.functions_active and function_profiler and function_profiler.OnStop then
		function_profiler.OnStop("Server", nil)
		runtime.hot_functions = summarize_functions()
	end
	local hooks_profiler = GProfiler and GProfiler.Profilers and GProfiler.Profilers.Get("Hooks")
	if runtime.hooks_active and hooks_profiler and hooks_profiler.OnStop then
		hooks_profiler.OnStop("Server", nil)
		runtime.hot_hooks = summarize_hooks()
	end
	if runtime.timers_active and GProfiler and GProfiler.Timers then
		GProfiler.Timers.IsDetoured = false
		runtime.hot_timers = summarize_timers()
	end
	local network_profiler = GProfiler and GProfiler.Profilers and GProfiler.Profilers.Get("Networking")
	if runtime.networking_active and network_profiler and network_profiler.OnStop then
		network_profiler.OnStop("Server", nil)
		local net_data = GProfiler.Net and GProfiler.Net.ProfileData or {}
		runtime.network_profile = { Inc = net_data.Inc or {}, Out = net_data.Out or {} }
	end
	for name, state in pairs(runtime.attribution or {}) do
		if state == "requested" then runtime.attribution[name] = "manual_required" end
	end
	local started = runtime.started_at
	local elapsed = SysTime() - started
	local result = {
		schema = 1,
		id = runtime.id,
		backend = runtime.backend,
		backend_detected = mounted_backend(),
		candidate_id = runtime.candidate_id,
		backend_source_revision = runtime.backend_source_revision,
		bridge_session_id = SESSION_ID,
		control_nonce = runtime.control_nonce,
		scenario = runtime.scenario,
		started_at = started,
		started_at_unix = runtime.started_unix,
		elapsed_seconds = elapsed,
		reason = reason or "manual",
		bridge_revision = BRIDGE_REVISION,
		server = {
			tick_interval = engine.TickInterval(),
			map = game.GetMap(),
			gprofiler = GProfiler ~= nil,
			gprofiler_version = GProfiler and GPROFILER_INSTALL_VERSION or nil,
			runtime_version = GProfiler and GProfiler.Version or nil,
			gprofiler_allow_superadmin = GProfiler and GProfiler.Config.AllowSuperAdmin or nil,
			gprofiler_use_express = GProfiler and GProfiler.Config.UseExpressNetworking or nil,
			sv_hibernate_think = GetConVar("sv_hibernate_think") and GetConVar("sv_hibernate_think"):GetInt() or nil,
			profile_warmup = runtime.warmup,
			profile_duration = runtime.test_duration,
			profile_sample_every = runtime.sample_every
		},
		attribution = runtime.attribution,
		fixture = runtime.fixture and { shots = runtime.fixture.shots, errors = runtime.fixture.errors, shot_target = runtime.fixture.shot_target, spall_calls = runtime.fixture.spall_calls, spall_errors = runtime.fixture.spall_errors, drive_steps = runtime.fixture.drive_steps, drive_target = runtime.fixture.drive_target, tracking_scans = runtime.fixture.tracking_scans, tracking_target = runtime.fixture.tracking_target, network_messages = runtime.fixture.network_messages, network_target = runtime.fixture.network_target, network_bits = runtime.fixture.network_bits, network_clients = table.Count(runtime.fixture.network_clients), network_client_acks = runtime.fixture.network_client_acks, network_client_duplicates = runtime.fixture.network_client_duplicates, network_client_missing = runtime.fixture.network_client_missing, network_client_unmatched = runtime.fixture.network_client_unmatched, network_client_frame_samples = runtime.fixture.network_client_frame_samples, network_client_frame_time_mean = runtime.fixture.network_client_frame_samples > 0 and runtime.fixture.network_client_frame_time_sum / runtime.fixture.network_client_frame_samples or 0, network_client_real_frame_time_mean = runtime.fixture.network_client_frame_samples > 0 and runtime.fixture.network_client_real_frame_time_sum / runtime.fixture.network_client_frame_samples or 0, network_client_rtt_samples = runtime.fixture.network_client_rtt_samples, network_client_rtt_mean = runtime.fixture.network_client_rtt_samples > 0 and runtime.fixture.network_client_rtt_sum / runtime.fixture.network_client_rtt_samples or 0, profile_bullets_active = runtime.fixture.profile_bullets_active, profile_bullets_peak = runtime.fixture.profile_bullets_peak, profile_bullets_removed = runtime.fixture.profile_bullets_removed, profile_bullet_cleanup_errors = runtime.fixture.profile_bullet_cleanup_errors, profile_bullets_zero_at_stop = runtime.fixture.profile_bullets_zero_at_stop, profile_backend_active_baseline = runtime.fixture.profile_backend_active_baseline, profile_backend_active_at_stop = runtime.fixture.profile_backend_active_at_stop, profile_backend_zero_at_stop = runtime.fixture.profile_backend_zero_at_stop, tank_shots_a = runtime.fixture.tank_shots_a, tank_shots_b = runtime.fixture.tank_shots_b, tank_shot_target = runtime.fixture.tank_shot_target, tank_errors = runtime.fixture.tank_errors, tank_damage_a = runtime.fixture.tank_damage_a, tank_damage_b = runtime.fixture.tank_damage_b, tank_penetrations_a = runtime.fixture.tank_penetrations_a, tank_penetrations_b = runtime.fixture.tank_penetrations_b, tank_callback_penetrations_a = runtime.fixture.tank_callback_penetrations_a, tank_callback_penetrations_b = runtime.fixture.tank_callback_penetrations_b, tank_entity_damage_a = runtime.fixture.tank_entity_damage_a, tank_entity_damage_b = runtime.fixture.tank_entity_damage_b, tank_trace_a = runtime.fixture.tank_trace_a, tank_trace_b = runtime.fixture.tank_trace_b, last_error = runtime.fixture.last_error } or nil,
		network_profile = runtime.network_profile,
		hot_functions = runtime.hot_functions,
		hot_hooks = runtime.hot_hooks,
		hot_timers = runtime.hot_timers,
		samples = runtime.samples,
		tick_deltas = runtime.tick_deltas,
		events = runtime.events,
		entity_counts = class_counts(),
		summary = {
			samples = #runtime.samples,
			frametime_p50 = percentile(runtime.frame_times, 0.50),
			frametime_p95 = percentile(runtime.frame_times, 0.95),
			frametime_p99 = percentile(runtime.frame_times, 0.99),
			frametime_p999 = percentile(runtime.frame_times, 0.999),
			frametime_max = #runtime.frame_times > 0 and math.max(unpack(runtime.frame_times)) or 0,
			tick_delta_p95_ms = percentile(runtime.tick_deltas, 0.95) * 1000,
			tick_delta_p99_ms = percentile(runtime.tick_deltas, 0.99) * 1000,
			tick_delta_p999_ms = percentile(runtime.tick_deltas, 0.999) * 1000,
			tick_delta_max_ms = (#runtime.tick_deltas > 0 and math.max(unpack(runtime.tick_deltas)) or 0) * 1000,
			hitches_over_25ms = 0,
			hitches_over_50ms = 0,
			hitches_over_100ms = 0,
			sample_cost_p95_us = percentile(runtime.sample_costs, 0.95) * 1000000
		}
	}
	if runtime.fixture then
		result.fixture.network_client_backend_states = table.GetKeys(runtime.fixture.network_client_backend_states or {})
		result.fixture.network_client_backend_mismatch = runtime.fixture.network_client_backend_mismatch or 0
	end
	for _, delta in ipairs(runtime.tick_deltas) do
		local ms = delta * 1000
		if ms > 25 then result.summary.hitches_over_25ms = result.summary.hitches_over_25ms + 1 end
		if ms > 50 then result.summary.hitches_over_50ms = result.summary.hitches_over_50ms + 1 end
		if ms > 100 then result.summary.hitches_over_100ms = result.summary.hitches_over_100ms + 1 end
	end

	Profile.last_result = result
	Profile.active = false
	Store:Stop("Server")
	Store:SetData("Server", result)
	write_result(result)
	return true
end

local function start(backend, scenario, duration, sample_every)
	if backend ~= "ace" and backend ~= "acf" then return false, "backend must be ace or acf" end
	if not Store then return false, "GProfiler has not loaded" end
	local detected = mounted_backend()
	if detected ~= backend then return false, "mounted backend is " .. detected end
	if Profile.active then return false, "profile already active" end
	if not Store:Start("Server", Entity(0)) then return false, "GProfiler store is busy" end

	local id = string.format("%s_%s_%d", backend, slug(scenario), os.time())
	Profile.runtime = {
		id = id,
		backend = backend,
		scenario = scenario,
		candidate_id = Profile.pending_candidate_id or (backend .. ":" .. scenario),
		backend_source_revision = Profile.pending_backend_source_revision,
		control_nonce = Profile.pending_nonce,
		started_at = SysTime(),
		started_unix = os.time(),
		last_sample = SysTime(),
		last_tick = SysTime(),
		sequence = 0,
		sample_every = math.max(1, tonumber(sample_every) or 6),
		warmup = math.max(0, tonumber(Profile.pending_warmup) or 0),
		test_duration = math.max(0, tonumber(Profile.pending_duration) or 30),
		samples = {},
		frame_times = {},
		sample_costs = {},
		tick_deltas = {},
		events = {},
		attribution = {}
	}
	Profile.active = true
	local runtime = Profile.runtime
	local pending_attribution = Profile.pending_attribution or {}
	Profile.pending_candidate_id = nil
	Profile.pending_backend_source_revision = nil
	Profile.pending_warmup = nil
	Profile.pending_duration = nil
	Profile.pending_attribution = nil
	Profile.pending_nonce = nil
	for _, name in ipairs(pending_attribution) do
		runtime.attribution[name] = GProfiler.Profilers.Get(name) and "requested" or "unavailable"
		if name == "Functions" and runtime.attribution[name] == "requested" then
			local function_profiler = GProfiler.Profilers.Get("Functions")
			if function_profiler and function_profiler.OnStart then
				function_profiler.OnStart("Server", nil)
				runtime.functions_active = true
			end
		end
		if name == "Hooks" and runtime.attribution[name] == "requested" then
			local hooks_profiler = GProfiler.Profilers.Get("Hooks")
			if hooks_profiler and hooks_profiler.OnStart then hooks_profiler.OnStart("Server", nil); runtime.hooks_active = true end
		end
		if name == "Timers" and runtime.attribution[name] == "requested" and GProfiler.Timers then
			GProfiler.Timers.Simple = {}
			GProfiler.Timers.Create = {}
			GProfiler.Timers.IsDetoured = true
			runtime.timers_active = true
		end
		if name == "Networking" and runtime.attribution[name] == "requested" then
			local network_profiler = GProfiler.Profilers.Get("Networking")
			if network_profiler and network_profiler.OnStart then
				network_profiler.OnStart("Server", nil)
				runtime.networking_active = true
			end
		end
	end
	timer.Simple((runtime.warmup or 0) + 0.1, function()
		if Profile.active and Profile.runtime == runtime then fixture_start(runtime) end
	end)

	hook.Add("Tick", SAMPLE_HOOK, function()
		local runtime = Profile.runtime
		runtime.sequence = runtime.sequence + 1
		local tick_now = SysTime()
		if tick_now - runtime.started_at >= runtime.warmup then
			runtime.tick_deltas[#runtime.tick_deltas + 1] = tick_now - runtime.last_tick
		end
		runtime.last_tick = tick_now
		if runtime.sequence % runtime.sample_every ~= 0 then return end
		if SysTime() - runtime.started_at < runtime.warmup then return end
		local started_at = SysTime()
		local now = CurTime()
		local frame_time = FrameTime()
		runtime.frame_times[#runtime.frame_times + 1] = frame_time
		runtime.samples[#runtime.samples + 1] = {
			sequence = runtime.sequence,
			curtime = now,
			walltime = SysTime(),
			frame_time = frame_time,
			players = #player.GetAll(),
			entities = #ents.GetAll()
		}
		runtime.sample_costs[#runtime.sample_costs + 1] = SysTime() - started_at
	end)

	for _, event_name in ipairs(EVENT_HOOKS) do
		hook.Add(event_name, HOOK_PREFIX .. event_name, function()
			local events = Profile.runtime.events
			events[event_name] = (events[event_name] or 0) + 1
		end)
	end

	if duration and tonumber(duration) and tonumber(duration) > 0 then
		timer.Create(HOOK_PREFIX .. "AutoStop", tonumber(duration) + (Profile.runtime.warmup or 0), 1, function() stop("duration") end)
	end
	return true
end

local function mark(name, amount)
	if not Profile.active then return false end
	local events = Profile.runtime.events
	events[name] = (events[name] or 0) + (tonumber(amount) or 1)
	return true
end

local function handle_control()
	if not file.Exists(CONTROL_FILE, "DATA") then return end
	local raw = file.Read(CONTROL_FILE, "DATA")
	file.Delete(CONTROL_FILE)
	local command = util.JSONToTable(raw or "")
	if not istable(command) then return end

	if command.op == "start" then
		Profile.pending_candidate_id = command.candidate_id
		Profile.pending_backend_source_revision = command.backend_source_revision
		Profile.pending_warmup = command.warmup
		Profile.pending_duration = command.stimulus_duration
		Profile.pending_attribution = command.attribution or {}
		Profile.pending_nonce = command.nonce
		local call_ok, result_or_error = pcall(start, command.backend, command.scenario or "manual", command.duration, command.sample_every)
		local err = call_ok and nil or tostring(result_or_error)
		write_ack({ op = "start", ok = call_ok and result_or_error ~= false, error = err, nonce = command.nonce, id = Profile.runtime and Profile.runtime.id })
	elseif command.op == "stop" then
		local call_ok, result_or_error = pcall(stop, command.reason or "control")
		local err = call_ok and nil or tostring(result_or_error)
		write_ack({ op = "stop", ok = call_ok and result_or_error ~= false, error = err, nonce = command.nonce, id = Profile.last_result and Profile.last_result.id })
	elseif command.op == "mark" then
		local ok = mark(command.name or "unnamed", command.amount)
		write_ack({ op = "mark", ok = ok, nonce = command.nonce })
	end
end

local function console_only(ply)
	return not IsValid(ply)
end

local function install_control_timer()
	timer.Remove(HOOK_PREFIX .. "Control")
	timer.Create(HOOK_PREFIX .. "Control", 0.25, 0, handle_control)
	-- Process a control file immediately after map initialization as well as on the interval.
	handle_control()
end

hook.Add("InitPostEntity", HOOK_PREFIX .. "InstallControl", install_control_timer)
install_control_timer()

hook.Add("ShutDown", HOOK_PREFIX .. "Shutdown", function()
	timer.Remove(HOOK_PREFIX .. "Control")
	if Profile.active then stop("shutdown") end
end)

concommand.Add("ace_acf_profile_start", function(ply, _, args)
	if not console_only(ply) then return end
	Profile.pending_candidate_id = nil
	Profile.pending_backend_source_revision = nil
	Profile.pending_warmup = nil
	Profile.pending_duration = nil
	Profile.pending_attribution = nil
	Profile.pending_nonce = nil
	local ok, err = start(args[1], args[2] or "manual", args[3], args[4])
	print(string.format("[ACE/ACF profiler] start=%s%s", tostring(ok), err and (" error=" .. err) or ""))
end)

concommand.Add("ace_acf_profile_stop", function(ply, _, args)
	if not console_only(ply) then return end
	print(string.format("[ACE/ACF profiler] stop=%s", tostring(stop(args[1] or "manual"))))
end)

concommand.Add("ace_acf_profile_mark", function(ply, _, args)
	if not console_only(ply) then return end
	print(string.format("[ACE/ACF profiler] mark=%s", tostring(mark(args[1] or "unnamed", args[2]))))
end)

concommand.Add("ace_acf_profile_dump", function(ply)
	if not console_only(ply) then return end
	if Profile.last_result then write_result(Profile.last_result) end
	print("[ACE/ACF profiler] last result written")
end)

local function register_profiler()
	if Store or not GProfiler or not GProfiler.Profilers then return end
	Store = GProfiler.Profilers.Register("ACE/ACF Scenario", {
		Realms = { "Server" },
		ServerOnly = true,
		OnStart = function() end,
		OnStop = function() end,
		WriteData = function() if Profile.last_result then write_result(Profile.last_result) end end
	})
end

hook.Add("GProfiler.Loaded", HOOK_PREFIX .. "Register", register_profiler)

if GProfiler and GProfiler.Ready then
	register_profiler()
end

file.Write("ace_acf_profile_loaded.json", util.TableToJSON({
	bridge_revision = BRIDGE_REVISION,
	loaded_at = SysTime(),
	backend_detected = mounted_backend()
}, true))
