if not CLIENT then return end

local NETWORK_MESSAGE = "ACE_ACF_Profile.NetBurst"
local NETWORK_ACK_MESSAGE = "ACE_ACF_Profile.NetBurstAck"

local function backend_markers()
	-- ACE deliberately keeps the shared ACF table for compatibility, so ACF.Classes
	-- alone is not an ACE/ACF discriminator.  ACE.GetMaterialData and ArmorTypes are
	-- shared ACE-side markers that are available in the client realm; the server-only
	-- ACE_PerformHitResolution function cannot be used here.
	local ace_marker = ACE and isfunction(ACE.GetMaterialData) and istable(ACE.ArmorTypes)
	local acf_marker = not ace_marker and ACF and istable(ACF.Classes)

	return ace_marker, acf_marker
end

net.Receive(NETWORK_MESSAGE, function()
	local sequence = net.ReadUInt(16)
	net.ReadString()

	net.Start(NETWORK_ACK_MESSAGE)
	net.WriteUInt(sequence, 16)
	net.WriteFloat(FrameTime())
	net.WriteFloat(RealFrameTime())
	local ace_marker, acf_marker = backend_markers()
	net.WriteBool(ace_marker)
	net.WriteBool(acf_marker)
	net.SendToServer()
end)
