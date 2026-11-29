if not SERVER then return end

hook.Add("InitPostEntity", "ACE_LiveArmorProbe", function()
	if not file.Exists("ace_live_autorun.txt", "DATA") then return end
	file.Delete("ace_live_autorun.txt")

	include("tests/ace/live_armor_scenarios.lua")
	timer.Simple(2, function()
		RunConsoleCommand("ace_live_armor_repeat", "3")
	end)
end)
