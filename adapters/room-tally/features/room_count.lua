---@param cs IsaacCS
---@param mod table
return function(cs, mod)
  cs.State(mod, "rooms", { type = "int", rate = "low" })
end
