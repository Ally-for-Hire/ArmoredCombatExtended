if not CLIENT then return end

local NETWORK_MESSAGE = "ACE_ACF_Profile.NetBurst"
local NETWORK_ACK_MESSAGE = "ACE_ACF_Profile.NetBurstAck"

local function backend_markers()
	return isfunction(ACE_PerformHitResolution), ACF and istable(ACF.Classes)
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
