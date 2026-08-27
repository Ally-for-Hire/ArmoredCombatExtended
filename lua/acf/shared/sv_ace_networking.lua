AddCSLuaFile()

util.AddNetworkString( "ACE_KilledByACF" )
util.AddNetworkString( "ACE_RenderDamage" )
util.AddNetworkString( "ACE_Notify" )
util.AddNetworkString( "ACE_ArmorSummary" )
util.AddNetworkString( "ace_smokewind" )
util.AddNetworkString( "ACE_CamOverride" )
util.AddNetworkString( "ACE_DPStatus" )
util.AddNetworkString( "ACE_Scalable_Network" )
util.AddNetworkString( "ACE_SendMessage" )
util.AddNetworkString( "ACE_Wind" )
util.AddNetworkString( "ACE_Vignette" )

-- Required projectile traffic is queued separately from ordinary ACE messages. Updates for the
-- same projectile coalesce, while spawn and terminal records remain distinct lifecycle facts.
util.AddNetworkString( "ACE_HotProjectile" )

ACE.Net = ACE.Net or {}

local HotProjectiles = {
	Pending = {},
	Count = 0,
	NextFlush = 0,
	FlushNow = false,
}

local MaxRecords = 48

local function NewPending(Index)
	local Entry = HotProjectiles.Pending[Index]
	if Entry then return Entry end

	Entry = {}
	HotProjectiles.Pending[Index] = Entry
	HotProjectiles.Count = HotProjectiles.Count + 1

	return Entry
end

local function Snapshot(Index, Bullet, Hit, HitPos)
	local Crate = Bullet.Crate
	if IsValid(Crate) then Crate = Crate:EntIndex() end

	return {
		Index = Index,
		Pos = HitPos or Bullet.Pos,
		Flight = Bullet.Flight or vector_origin,
		Hit = Hit or 0,
		Crate = tonumber(Crate) or 0,
		Missile = not IsValid(Bullet.Gun) or Bullet.Gun:GetClass() == "ace_missile",
	}
end

--- Queue a required projectile lifecycle record for the next hot-path flush.
-- @param Index number ACE projectile identity.
-- @param Bullet table authoritative projectile data.
-- @param Type string "Init" or "Update".
-- @param Hit number terminal hit kind, or zero for a correction.
-- @param HitPos Vector terminal position, when applicable.
function ACE.Net.QueueProjectile(Index, Bullet, Type, Hit, HitPos)
	if not Index or not Bullet or not Bullet.Pos then return end

	local Entry = NewPending(Index)
	local Record = Snapshot(Index, Bullet, Hit, HitPos)

	if Type == "Init" then
		Entry.Spawn = nil
		Entry.Update = nil
		Entry.Impacts = nil
		Entry.ImpactHead = nil
		Entry.Terminal = nil
		Entry.Spawn = Record
	elseif Hit == 1 then
		Entry.Terminal = Record
		HotProjectiles.FlushNow = true
	elseif Hit and Hit > 1 then
		Entry.Impacts = Entry.Impacts or {}
		Entry.Impacts[#Entry.Impacts + 1] = Record
		HotProjectiles.FlushNow = true
	else
		Entry.Update = Record
	end

	if Type == "Init" then
		HotProjectiles.FlushNow = true
	end
end

local function WriteRecord(Record, IsSpawn)
	net.WriteUInt(Record.Index, 13)
	net.WriteBool(IsSpawn)
	net.WriteVector(Record.Pos)
	net.WriteVector(Record.Flight)

	if IsSpawn then
		net.WriteEntity(Entity(Record.Crate))
		net.WriteBool(Record.Missile)
	else
		net.WriteUInt(Record.Hit, 2)
	end
end

local function SendRecords(Records, Recipient)
	if #Records == 0 then return end

	net.Start("ACE_HotProjectile")
	net.WriteUInt(#Records, 6)

	for _, Record in ipairs(Records) do
		WriteRecord(Record.Data, Record.Spawn)
	end

	if Recipient then
		net.Send(Recipient)
	else
		net.Broadcast()
	end
end

local function AddRecord(Records, RecordCount, Data, Spawn)
	if not Data or RecordCount >= MaxRecords then return RecordCount, false end

	RecordCount = RecordCount + 1
	Records[RecordCount] = { Data = Data, Spawn = Spawn }

	return RecordCount, true
end

--- Flush bounded required projectile records to connected clients.
-- @param Force boolean bypass the adaptive flush interval.
function ACE.Net.FlushProjectiles(Force)
	local Now = CurTime()
	if not Force and Now < HotProjectiles.NextFlush then return end
	if HotProjectiles.Count == 0 then return end

	local Records = {}
	local Removed = {}
	local RecordCount = 0

	for Index, Entry in pairs(HotProjectiles.Pending) do
		local Complete = true
		local Added

		if Entry.Spawn then
			RecordCount, Added = AddRecord(Records, RecordCount, Entry.Spawn, true)
			if Added then Entry.Spawn = nil else Complete = false end
		end
		if Entry.Update then
			RecordCount, Added = AddRecord(Records, RecordCount, Entry.Update, false)
			if Added then Entry.Update = nil else Complete = false end
		end
		if Entry.Impacts then
			Entry.ImpactHead = Entry.ImpactHead or 1
			while Entry.ImpactHead <= #Entry.Impacts do
				RecordCount, Added = AddRecord(Records, RecordCount, Entry.Impacts[Entry.ImpactHead], false)
				if not Added then Complete = false break end
				Entry.ImpactHead = Entry.ImpactHead + 1
			end
			if Entry.ImpactHead > #Entry.Impacts then
				Entry.Impacts = nil
				Entry.ImpactHead = nil
			end
		end
		if Entry.Terminal then
			RecordCount, Added = AddRecord(Records, RecordCount, Entry.Terminal, false)
			if Added then Entry.Terminal = nil else Complete = false end
		end

		if Complete then
			Removed[#Removed + 1] = Index
		end
		if RecordCount >= MaxRecords then break end
	end

	for _, Index in ipairs(Removed) do
		HotProjectiles.Pending[Index] = nil
		HotProjectiles.Count = HotProjectiles.Count - 1
	end

	SendRecords(Records)
	HotProjectiles.FlushNow = false
	HotProjectiles.NextFlush = Now + math.Clamp(0.05 + HotProjectiles.Count / 128 * 0.15, 0.05, 0.2)
end

hook.Add("Think", "ACE_NetRequiredProjectiles", function()
	ACE.Net.FlushProjectiles(HotProjectiles.FlushNow)
end)
