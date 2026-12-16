ardour {
	["type"]    = "EditorAction",
	name        = "CoPro: vocal stacks (doubles + L/R)",
	license     = "MIT",
	author      = "CoPro",
	description = [[
Builds the full vocal layout at the top of the session (idempotent, only adds what is missing):

  REC                (red, record-only, no output)
  LEAD VOX           centre
  LEAD DBL L / R     doubles, hard-panned L and R, -7 dB, own chain
  ADLIBS             wide
  ADLIB L / R        adlib stack, hard-panned L and R, -3 dB
  BG HARM L / R      backing harmonies, hard-panned L and R, -9 dB

Every vocal track takes the same mic input as REC; nothing but REC is armed. All are colour-coded pink/violet
(colour-coded).
Sends: plate/delay returns if present.
]]
}

local LEAD_TPL  = "VOX 02 UPFRONT RAP"
local ADLIB_TPL = "VOX 10 WIDE ADLIBS"
local RT = os.getenv ("HOME") .. "/.config/ardour9/route_templates/"
local RED = 0xE53935FF

-- name, template, pan (0=L, .5=C, 1=R), fader dB, colour, plate send dB, delay send dB
local STACK = {
	{ "LEAD VOX",    nil,        0.5,    0, 0xFF4FA3FF, -14, -17 },
	{ "LEAD DBL L",  LEAD_TPL,   0.0,   -7, 0xE0408FFF, -18, -99 },
	{ "LEAD DBL R",  LEAD_TPL,   1.0,   -7, 0xE0408FFF, -18, -99 },
	{ "ADLIBS",      nil,        0.5,    0, 0xFF8FC8FF,  -9, -12 },
	{ "ADLIB L",     ADLIB_TPL,  0.0,   -3, 0xFFA6D2FF,  -9, -12 },
	{ "ADLIB R",     ADLIB_TPL,  1.0,   -3, 0xFFA6D2FF,  -9, -12 },
	{ "BG HARM L",   ADLIB_TPL,  0.0,   -9, 0xD28CFFFF, -12, -99 },
	{ "BG HARM R",   ADLIB_TPL,  1.0,   -9, 0xD28CFFFF, -12, -99 },
}

function factory () return function ()
	local created, notes = {}, {}
	local function get (n) local r = Session:route_by_name (n); if r:isnil () then return nil end; return r end
	local function color (r, c) pcall (function () r:presentation_info_ptr ():set_color (c) end) end

	-- REC (top, record-only)
	local rec = get ("REC")
	if not rec then
		rec = Session:new_audio_track (1, 2, ARDOUR.RouteGroup (), 1, "REC", ARDOUR.PresentationInfo.max_order, ARDOUR.TrackMode.Normal, true):front ()
		created[#created + 1] = "REC"
	end
	color (rec, RED)
	rec:output ():disconnect_all (nil)

	-- mic source: whatever REC listens to, else first physical capture port
	local eng = Session:engine ()
	local src
	local _, ct = eng:get_connections (rec:input ():audio (0):name (), C.StringVector ())
	for c in ct[2]:iter () do src = c; break end
	if not src then
		local _, t = eng:get_backend_ports ("", ARDOUR.DataType ("audio"), ARDOUR.PortFlags.IsOutput | ARDOUR.PortFlags.IsPhysical, C.StringVector ())
		for n in t[4]:iter () do src = n; break end
		if src then rec:input ():audio (0):connect (src) end
	end

	local plate, delay = get ("PLATE VERB"), get ("DELAY")
	local function send (from, bus, db)
		if not bus or db < -90 then return end
		for i = 0, 60 do                     -- already sent?
			local p = from:nth_processor (i)
			if p:isnil () then break end
			if not p:to_send ():isnil () and tostring (p:display_name ()):find (tostring (bus:name ()), 1, true) then return end
		end
		local l = ARDOUR.RouteListPtr (); l:push_back (from)
		Session:add_internal_sends (bus, ARDOUR.Placement.PostFader, l)
		for i = 0, 60 do
			local p = from:nth_processor (i)
			if p:isnil () then break end
			local s = p:to_send ()
			if not s:isnil () and tostring (p:display_name ()):find (tostring (bus:name ()), 1, true) then
				s:gain_control ():set_value (ARDOUR.DSP.dB_to_coefficient (db), PBD.GroupControlDisposition.NoGroup)
			end
		end
	end

	local order = 1                          -- 0 = Master
	local order_list = { rec }
	for _, v in ipairs (STACK) do
		local nm, tpl, pan, db, col, pdb, ddb = table.unpack (v)
		local r = get (nm)
		if not r then
			if not tpl then goto continue end   -- LEAD VOX / ADLIBS missing: not ours to invent
			local l = Session:new_route_from_template (1, ARDOUR.PresentationInfo.max_order, RT .. tpl .. ".template", nm, ARDOUR.PlaylistDisposition.NewPlaylist)
			if l:size () == 0 then notes[#notes + 1] = "template failed: " .. tpl; goto continue end
			r = l:front ()
			created[#created + 1] = nm
			r:gain_control ():set_value (ARDOUR.DSP.dB_to_coefficient (db), PBD.GroupControlDisposition.NoGroup)
			pcall (function () r:pan_azimuth_control ():set_value (pan, PBD.GroupControlDisposition.NoGroup) end)
			send (r, plate, pdb); send (r, delay, ddb)
		end
		color (r, col)
		-- same mic as REC
		if src and r:to_track ():isnil () == false then
			local io = r:input ()
			io:disconnect_all (nil)
			for ch = 0, io:n_ports ():n_audio () - 1 do io:audio (ch):connect (src) end
		end
		order_list[#order_list + 1] = r
		::continue::
	end

	-- layout: Master, REC, vocal stack, then everything else in existing order
	local seen = {}
	for _, r in ipairs (order_list) do seen[r:name ()] = true end
	local rest = {}
	for r in Session:get_routes ():iter () do
		if not seen[r:name ()] and not r:is_master () and not r:is_monitor () then rest[#rest + 1] = r end
	end
	table.sort (rest, function (a, b) return a:presentation_info_ptr ():order () < b:presentation_info_ptr ():order () end)
	local want = {}
	for _, r in ipairs (order_list) do want[#want + 1] = r end
	for _, r in ipairs (rest) do want[#want + 1] = r end
	for pass = 1, 6 do                       -- Ardour shuffles neighbours on every set; repeat until it sticks
		for i = #want, 1, -1 do want[i]:set_presentation_order (i) end
		local ok = true
		for i, r in ipairs (want) do if r:presentation_info_ptr ():order () ~= i then ok = false end end
		if ok then break end
	end

	rec:to_track ():rec_enable_control ():set_value (1, PBD.GroupControlDisposition.NoGroup)

	local msg = "Vocal layout ready.\nMic input: " .. (src or "NOT FOUND - connect REC input by hand")
		.. "\nAdded: " .. (#created > 0 and table.concat (created, ", ") or "nothing (already complete)")
		.. (#notes > 0 and ("\nNotes: " .. table.concat (notes, "; ")) or "")
		.. "\n\nREC is armed. Arm LEAD VOX for the main take; arm DBL L / DBL R for the doubles, ADLIB L / R and BG HARM L / R for stacks."
	if LuaDialog and not CopRO_HEADLESS then
		LuaDialog.Message ("CoPro vocal stacks", msg, LuaDialog.MessageType.Info, LuaDialog.ButtonType.Close):run ()
	else
		print (msg)
	end
end end
