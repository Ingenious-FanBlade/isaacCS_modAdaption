-- 每次 load 都运行真实骨架。只模拟原 Mod 的公开接口和联机层，不加载创意工坊代码。
return function(spec)
  local t = {}

  function t.entity(kind, variant, data)
    local ent = { Type = kind, Variant = variant or 0, SubType = 0, data = data or {} }
    function ent:GetData() return self.data end
    function ent:ToPlayer() if self.Type == 1 then return self end end
    function ent:ToFamiliar() if self.Type == 3 then return self end end
    function ent:ToKnife() if self.Type == 8 then return self end end
    function ent:Exists() return true end
    return ent
  end

  function t.load(side)
    local host, client = t.entity(1), t.entity(1)
    local game = spec.game({ player = host })
    local env = game.env
    local mod = env.RegisterMod("Samael", 1)
    local hooks, callbacks, fields = {}, {}, {}
    local e = { game = game, mod = mod, hooks = hooks, before = {}, host = host, client = client,
      side = side, states = {}, entities = {}, babies = {}, blades = {}, overrides = 0, shaders = {} }
    game.players[2] = client
    e.body = side == "client" and client or host
    env.EntityType.ENTITY_ISAAC, env.EntityType.ENTITY_THE_LAMB = 102, 273
    env.FamiliarVariant = { MINISAAC = 228 }
    env.EntityPtr = function(ent) return { Ref = ent } end
    env.Sprite = function() return {} end
    env.PauseMenu = { GetState = function() return e.pause end }
    env.PauseScreenCompletionMarksAPI = {}
    function env.PauseScreenCompletionMarksAPI:Shaderhook(name)
      spec.equal(self, env.PauseScreenCompletionMarksAPI)
      table.insert(e.shaders, name)
    end
    -- 动态变体用测试值，避免测试依赖其他 Mod 的加载顺序。
    mod.ENTITIES = { FORGOTTEN_SOUL = { Var = 901 }, MEMENTO_MORI_SIGIL = { Var = 902 },
      BARGAINING_DEAL = { ID = 617, Var = 2 } }
    env.Isaac.GetEntityVariantByName = function(name)
      if name == "(Samael) Thanatos Coffin" then return 903 end
    end
    mod.PERSISTENT_DATA = {}
    function mod:GetPersistentData(key)
      self.PERSISTENT_DATA[key] = self.PERSISTENT_DATA[key] or {}
      return self.PERSISTENT_DATA[key]
    end
    function mod:GetAllRunData() return self:GetPersistentData("RUN") end
    function mod:InitFakeDeathAnimOverrides() e.overrides = e.overrides + 1 end
    function hooks.runsGameplay() return true end
    function hooks.isLocalPlayer() return true end
    function hooks.pauseScreenPlayer() return host end
    function hooks.pauseMenuState() return nil end
    function hooks.lilithBabies() return e.babies end
    function hooks.loadThrownScytheSprite(player, sprite, bladeOnly)
      table.insert(e.blades, { player = player, sprite = sprite, bladeOnly = bladeOnly })
    end
    for k, v in pairs(hooks) do e.before[k] = v end
    mod.IsaacCSHooks = hooks
    env.SamaelMod = mod

    if side then
      local api = { api = 2, _isaaccs = { native = true } }
      env.IsaacCS = api
      function api.Declare(owner)
        if owner == mod then e.declared = true end
      end
      function api.WhenModLoaded(name, bind)
        spec.equal(name, mod.Name)
        bind(mod)
      end
      function api.IsClient() return e.side == "client" end
      function api.GetLocalPlayer() return e.body end
      function api.IsLocalPlayer(player) return player == e.body or player == e.secondBody end
      function api.State(owner, key, opts)
        spec.equal(owner, mod)
        e.states[key] = opts
      end
      function api.EntityState(owner, key, opts)
        spec.equal(owner, mod)
        e.entities[key] = opts
      end
      function api.EntityData(owner, filter, types)
        spec.equal(owner, mod)
        fields[filter.type] = fields[filter.type] or {}
        for key, kind in pairs(types) do
          fields[filter.type][key] = { type = kind, filter = filter }
        end
      end
      for _, id in ipairs({ "CLIENT_ENTITY_INSTALLED", "CLIENT_ENTITY_REMOVED", "CLIENT_SCENE_STARTED",
          "CLIENT_SCENE_ENDED", "CLIENT_STATE_CHANGED" }) do api[id] = id end
      function api.AddCallback(_, id, fn)
        callbacks[id] = callbacks[id] or {}
        table.insert(callbacks[id], fn)
      end
    end
    function e.fire(id, ...)
      for _, fn in ipairs(callbacks[id] or {}) do fn(...) end
    end
    function e.field(kind, key, variant)
      assert(e.declared, "没有声明 Samael")
      local field = assert((fields[kind] or {})[key], "缺少 EntityData " .. key)
      if field.filter.variant then spec.equal(field.filter.variant, variant) end
      spec.equal(field.filter.subtype, nil)
      return field.type
    end
    function e.state(key)
      assert(e.declared, "没有声明 Samael")
      local opts = assert(e.states[key], "缺少 State " .. key)
      spec.equal(opts.scope or "global", "global")
      return opts
    end
    function e.entityState(key, kind, variant)
      assert(e.declared, "没有声明 Samael")
      local opts = assert(e.entities[key], "缺少 EntityState " .. key)
      spec.equal(opts.filter.type, kind)
      if opts.filter.variant then spec.equal(opts.filter.variant, variant) end
      return opts
    end
    env.include("main")
    return e
  end

  -- 按声明拷贝字段，未声明的字段不能碰巧随 Host 的表到达客机。
  function t.copy(kind, value)
    if value == nil then return nil end
    if type(kind) == "string" then
      if kind == "int" then spec.equal(math.type(value), "integer")
      elseif kind == "bool" then spec.equal(type(value), "boolean")
      elseif kind == "float" or kind == "number" then spec.equal(type(value), "number")
      elseif kind == "vector" then assert(value.X and value.Y)
      elseif kind == "color" then assert(value.R)
      else error("本用例不支持的值类型 " .. kind) end
      return value
    end
    if kind.string then
      assert(type(value) == "string" and #value <= kind.string.max)
      return value
    end
    local result = {}
    if kind.struct then
      for key, field in pairs(kind.struct) do result[key] = t.copy(field, value[key]) end
    elseif kind.list then
      assert(#value <= kind.list.max)
      for i, item in ipairs(value) do result[i] = t.copy(kind.list.of, item) end
    else
      local count = 0
      for key, item in pairs(value) do
        count = count + 1
        assert(count <= kind.map.max)
        spec.equal(type(key), kind.map.key == "int" and "number" or "string")
        result[key] = t.copy(kind.map.of, item)
      end
    end
    return result
  end

  function t.sync(host, client, key)
    local src, dest = host.state(key), client.state(key)
    local value = host.mod[key]
    if src.get then value = src.get() end
    value = t.copy(src.type, value)
    if dest.set then dest.set(value) else client.mod[key] = value end
  end

  function t.offline()
    local e = t.load(nil)
    for k, fn in pairs(e.before) do spec.equal(e.hooks[k], fn) end
    for k, fn in pairs(e.hooks) do spec.equal(e.before[k], fn) end
  end
  return t
end
