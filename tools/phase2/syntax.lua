local paths = assert(loadfile(arg[1], "t", {}))()
local ok = true
for _, path in ipairs(paths) do
  local chunk, message = loadfile(path, "t", {})
  if not chunk then
    io.stderr:write(message, "\n")
    ok = false
  end
end
if not ok then os.exit(1) end
