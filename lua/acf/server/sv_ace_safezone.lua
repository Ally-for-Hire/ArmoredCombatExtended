if CLIENT then return end

ACE = ACE or {}
local this = ACE.Permissions
local SafezoneState = ACE.SafezoneTransitionState or { Plyzones = {} }
ACE.SafezoneTransitionState = SafezoneState
local plyzones = SafezoneState.Plyzones

hook.Add("PlayerDisconnected", "ACE_SafezoneDisconnect", function(ply)
	plyzones[ply:SteamID()] = nil
end)
local SafezoneSchedulerKey = "ACE.SafezoneTransition"
local SafezoneThinkGeneration = 0
local SafezoneThinkDelay = engine.TickInterval()

local function DetectSafezoneTransition()
	for _, ply in pairs(player.GetAll()) do
		local sid = ply:SteamID()
		local pos = ply:GetPos()
		local oldzone = plyzones[sid]
		local zone = this.IsInSafezone(pos) or nil
		plyzones[sid] = zone

		if oldzone ~= zone then
			hook.Call("ACE_PlayerChangedZone", GAMEMODE, ply, zone, oldzone)
		end
	end
end

local function EnableSafezoneTransitionScheduler()
	SafezoneThinkGeneration = SafezoneThinkGeneration + 1
	hook.Remove("Think", "ACE_DetectSZTransition")
	local scheduler = ACE.Scheduler
	local generation = SafezoneThinkGeneration
	scheduler.Attach(SafezoneSchedulerKey, function(_, now)
		if generation ~= SafezoneThinkGeneration then return end
		DetectSafezoneTransition()
		scheduler.Reschedule(SafezoneSchedulerKey, now + SafezoneThinkDelay)
	end, CurTime() + SafezoneThinkDelay)
end

local function DisableSafezoneTransitionScheduler()
	SafezoneThinkGeneration = SafezoneThinkGeneration + 1
	if ACE.Scheduler then ACE.Scheduler.Detach(SafezoneSchedulerKey) end
	hook.Add("Think", "ACE_DetectSZTransition", DetectSafezoneTransition)
end

local SafezoneTransitionAdapter = {
	Enable = EnableSafezoneTransitionScheduler,
	Disable = DisableSafezoneTransitionScheduler,
}

if ACE.Scheduler then
	ACE.Scheduler.RegisterAdapter(SafezoneSchedulerKey, EnableSafezoneTransitionScheduler, DisableSafezoneTransitionScheduler)
else
	ACE.SchedulerAdapterDefinitions = ACE.SchedulerAdapterDefinitions or {}
	ACE.SchedulerAdapterDefinitions[SafezoneSchedulerKey] = SafezoneTransitionAdapter
end

if not (ACE.Scheduler and ACE.Scheduler.Enabled) then
	hook.Add("Think", "ACE_DetectSZTransition", DetectSafezoneTransition)
end
