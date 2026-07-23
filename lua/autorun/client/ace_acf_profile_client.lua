if not CLIENT then return end

local NETWORK_MESSAGE = "ACE_ACF_Profile.NetBurst"
local NETWORK_ACK_MESSAGE = "ACE_ACF_Profile.NetBurstAck"

local function backend_markers()
	-- ACE deliberately keeps the shared ACF table for compatibility, so ACF.Classes
	-- alone is not an ACE/ACF discriminator. ACE.GetMaterialData and ArmorTypes are
	-- client-side ACE markers. ACF3's client-loaded settings API is a separate marker;
	-- do not gate it off when ACE is present, because both markers must expose a mixed mount.
	local ace_marker = ACE and isfunction(ACE.GetMaterialData) and istable(ACE.ArmorTypes)
	local acf_marker = ACF and istable(ACF.Classes) and isfunction(ACF.DefineSetting)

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
