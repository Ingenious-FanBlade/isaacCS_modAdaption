-- A fresh game environment for each offline load or specification case.
return function(folder, sdk, options)
  local callbacks, includes, mods = {}, {}, {}
  local api = options.api
  local env = {
    assert = assert, error = error, ipairs = ipairs, next = next, pairs = pairs, pcall = pcall,
    rawequal = rawequal, rawget = rawget, rawlen = rawlen, rawset = rawset, select = select,
    setmetatable = setmetatable, getmetatable = getmetatable, tonumber = tonumber, tostring = tostring,
    type = type, xpcall = xpcall, math = {}, string = {}, table = {}, utf8 = {},
    ModCallbacks = {}, Keyboard = {},
    EntityType = { ENTITY_NULL = 0, ENTITY_PLAYER = 1, ENTITY_TEAR = 2, ENTITY_FAMILIAR = 3, ENTITY_BOMB = 4,
      ENTITY_PICKUP = 5, ENTITY_SLOT = 6, ENTITY_LASER = 7, ENTITY_KNIFE = 8, ENTITY_PROJECTILE = 9,
      ENTITY_EFFECT = 1000 },
  }
  for name, lib in pairs({ math = math, string = string, table = table, utf8 = utf8 }) do
    for key, value in pairs(lib) do env[name][key] = value end
  end
  -- Give game callbacks stable names so specs can dispatch them.
  setmetatable(env.ModCallbacks, { __index = function(_, name) return name end })
  for byte = 48, 57 do env.Keyboard["KEY_" .. string.char(byte)] = byte end
  for byte = 65, 90 do env.Keyboard["KEY_" .. string.char(byte)] = byte end
  for i = 1, 25 do env.Keyboard["KEY_F" .. i] = 289 + i end
  for i = 0, 9 do env.Keyboard["KEY_KP_" .. i] = 320 + i end
  local namedKeys = {
    SPACE = 32, APOSTROPHE = 39, COMMA = 44, MINUS = 45, PERIOD = 46, SLASH = 47,
    SEMICOLON = 59, EQUAL = 61, LEFT_BRACKET = 91, BACKSLASH = 92, RIGHT_BRACKET = 93, GRAVE_ACCENT = 96,
    WORLD_1 = 161, WORLD_2 = 162, ESCAPE = 256, ENTER = 257, TAB = 258, BACKSPACE = 259,
    INSERT = 260, DELETE = 261, RIGHT = 262, LEFT = 263, DOWN = 264, UP = 265,
    PAGE_UP = 266, PAGE_DOWN = 267, HOME = 268, END = 269, CAPS_LOCK = 280, SCROLL_LOCK = 281,
    NUM_LOCK = 282, PRINT_SCREEN = 283, PAUSE = 284, KP_DECIMAL = 330, KP_DIVIDE = 331,
    KP_MULTIPLY = 332, KP_SUBTRACT = 333, KP_ADD = 334, KP_ENTER = 335, KP_EQUAL = 336,
    LEFT_SHIFT = 340, LEFT_CONTROL = 341, LEFT_ALT = 342, LEFT_SUPER = 343,
    RIGHT_SHIFT = 344, RIGHT_CONTROL = 345, RIGHT_ALT = 346, RIGHT_SUPER = 347, MENU = 348,
  }
  for key, value in pairs(namedKeys) do env.Keyboard["KEY_" .. key] = value end

  local game = { env = env, mods = mods, text = {}, players = { options.player }, localPlayer = options.player }
  env._G = env
  env.IsaacCS = api
  env.Isaac = {
    GetPlayer = function(index) return game.players[index + 1] end,
    RenderText = function(line) game.text[#game.text + 1] = line end,
    GetString = function(_, name) return game.translations and game.translations[name] end,
  }
  env.EntityConfig = { GetPlayer = function(kind) return game.playerConfig and game.playerConfig[kind] end }
  env.Game = function() return { GetNumPlayers = function() return #game.players end } end

  function env.RegisterMod(name, version)
    assert(type(name) == "string" and name ~= "" and not name:find("%z") and math.type(version) == "integer",
      "invalid RegisterMod arguments")
    local mod = { Name = name }
    function mod:AddCallback(id, fn, filter)
      assert(type(fn) == "function", "AddCallback requires a function")
      callbacks[id] = callbacks[id] or {}
      table.insert(callbacks[id], { owner = self, fn = fn, filter = filter })
    end
    mods[name] = mod
    if options.register then options.register(mod) end
    return mod
  end

  function game:fire(id, ...)
    for _, callback in ipairs(callbacks[id] or {}) do
      if callback.filter == nil or callback.filter == ... then callback.fn(callback.owner, ...) end
    end
  end

  function game:load(path)
    return assert(loadfile(path, "t", env))()
  end

  function env.include(name)
    assert(type(name) == "string" and name:match("^[%w_%-][%w_%.%/-]*$")
      and not name:find("..", 1, true), "invalid include name")
    name = name:gsub("%.lua$", ""):gsub("%.", "/")
    local path = name == "isaaccs_sdk" and sdk or folder .. "/" .. name .. ".lua"
    if not includes[path] then includes[path] = table.pack(game:load(path)) end
    return table.unpack(includes[path], 1, includes[path].n)
  end
  env.require = env.include
  return game
end
