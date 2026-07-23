if not CLIENT then return end

local NETWORK_MESSAGE = "ACE_ACF_Profile.NetBurst"
local NETWORK_ACK_MESSAGE = "ACE_ACF_Profile.NetBurstAck"

net.Receive(NETWORK_MESSAGE, function()
	local sequence = net.ReadUInt(16)
	net.ReadString()

	net.Start(NETWORK_ACK_MESSAGE)
	net.WriteUInt(sequence, 16)
	net.WriteFloat(FrameTime())
	net.WriteFloat(RealFrameTime())
	net.SendToServer()
end)
