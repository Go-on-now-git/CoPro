ardour {
	["type"]    = "EditorAction",
	name        = "CoPro: REC track + take setup",
	license     = "MIT",
	author      = "CoPro",
	description = [[
Adds a red, record-only "REC" track at the very top (no output, so you never hear it twice) and
wires it for take-stacking:

* REC and every vocal track (LEAD VOX, ADLIBS, and any track named VOX* or TAKE*) take the SAME mic input.
* REC is armed. Arm whichever vocal track(s) you want, hit record: REC captures the raw take and each
  armed track captures the same take on its own layer (each pass stacks as a new take; right-click the
  track name > Layers > Stacked to see the takes as rows).
* Idempotent: running it again only re-links the inputs.
]]
}

function factory () return function ()
	local VOCALS = { ["LEAD VOX"] = true, ["ADLIBS"] = true }
	local RED = 0xE53935FF

	-- find or create REC at the top (order 0)
	local rec = Session:route_by_name ("REC")
	if rec:isnil () then
		local l = Session:new_audio_track (1, 2, ARDOUR.RouteGroup (), 1, "REC", 0, ARDOUR.TrackMode.Normal, true)
		rec = l:front ()
	end
	pcall (function () rec:presentation_info_ptr ():set_color (RED) end)
	rec:output ():disconnect_all (nil)                       -- rec-only: no output

	-- source port(s): whatever REC's input is connected to; else the first physical capture port
	local eng = Session:engine ()
	local src = {}
	local rin = rec:input ():audio (0)
	local _, ct = eng:get_connections (rin:name (), C.StringVector ())
	for c in ct[2]:iter () do src[#src + 1] = c end
	if #src == 0 then
		local _, t = eng:get_backend_ports ("", ARDOUR.DataType ("audio"), ARDOUR.PortFlags.IsOutput | ARDOUR.PortFlags.IsPhysical, C.StringVector ())
		for n in t[4]:iter () do src[#src + 1] = n; break end
		if #src > 0 then rin:connect (src[1]) end
	end

	-- vocal tracks: same input as REC
	local linked = {}
	for r in Session:get_routes ():iter () do
		local nm = r:name ()
		local t = r:to_track ()
		if not t:isnil () and nm ~= "REC" and (VOCALS[nm] or nm:sub (1, 3) == "VOX" or nm:sub (1, 4) == "TAKE") then
			if #src > 0 then
				local io = r:input ()
				io:disconnect_all (nil)
				for ch = 0, io:n_ports ():n_audio () - 1 do
					io:audio (ch):connect (src[1])        -- mono mic into every channel (dual-mono)
				end
				linked[#linked + 1] = nm
			end
		end
	end

	-- arm REC
	rec:to_track ():rec_enable_control ():set_value (1, PBD.GroupControlDisposition.NoGroup)

	local msg = "REC ready at the top (no output, armed).\nInput: " .. (src[1] or "NOT FOUND - connect REC input manually")
		.. "\nLinked to the same mic: " .. (#linked > 0 and table.concat (linked, ", ") or "none")
		.. "\n\nArm LEAD VOX / ADLIBS / any track you want, then record.\nTakes stack as layers (right-click track name > Layers > Stacked)."
	LuaDialog.Message ("CoPro REC setup", msg, LuaDialog.MessageType.Info, LuaDialog.ButtonType.Close):run ()
end end
