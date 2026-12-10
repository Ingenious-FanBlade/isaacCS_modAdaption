-- 按 analysis/rangevis.yml 的钩子接口打桩：getChargePlayer()、swingTables()、adoptBeamLaser(laser)
return function(spec)
  local REGISTER = "Azazel's RangeVis"

  -- 模拟同步传输：客机拿到的是新表，不是 Host 的活表
  local function copy(value)
    if type(value) ~= "table" then return value end
    local result = {}
    for key, item in pairs(value) do result[key] = copy(item) end
    return result
  end

  -- side 为 "host"、"client" 时桩出联机层；为 nil 时不桩，走 SDK 的单机实现
  local function load(side, localBody)
    local hostBody = { name = "host" }
    local declared = { State = {}, EntityData = {} }
    local api
    if side then
      api = {
        api = 2, _isaaccs = { native = true },
        Declare = function() end,
        IsClient = function() return side == "client" end,
        GetLocalPlayer = function() return localBody or hostBody end,
        IsLocalPlayer = function(player) return player == (localBody or hostBody) end,
        State = function(_, name, opts) declared.State[name] = opts end,
        EntityData = function(_, filter, fields)
          for name, kind in pairs(fields) do declared.EntityData[name] = { filter = filter, type = kind } end
        end,
        EntityState = function() end, Intent = function() end, Keys = function() end,
        AddCallback = function() end, MarkDirty = function() end, SendIntent = function() end,
      }
    end
    local game = spec.game({ player = hostBody, api = api })
    local original = game.env.RegisterMod(REGISTER, 1)
    local scale, offset, adopted = {}, {}, {}
    -- 补丁里的默认实现：玩家 0、文件级 local 的两张活表、原来的四行激光写入
    local hooks = {
      getChargePlayer = function() return game.env.Isaac.GetPlayer(0) end,
      swingTables = function() return scale, offset end,
      adoptBeamLaser = function(laser) adopted[#adopted + 1] = laser end,
    }
    local before = {}
    for name, fn in pairs(hooks) do before[name] = fn end
    original.IsaacCSHooks = hooks
    if api then
      function api.WhenModLoaded(name, bind)
        spec.equal(name, REGISTER)
        bind(original)
      end
    end
    game.env.include("main")
    return { game = game, hooks = hooks, before = before, declared = declared, scale = scale, offset = offset,
             adopted = adopted, hostBody = hostBody }
  end

  local function swing(env)
    return assert(env.declared.State.swing, "没有声明 swing")
  end

  spec.case("客机的蓄力显示跟随房主的身体而不是本机身体", function()
    local me = { name = "client" }
    spec.equal(load("client", me).hooks.getChargePlayer(), me)
    local host = load("host")
    spec.equal(host.hooks.getChargePlayer(), host.hostBody)
  end)

  spec.case("客机上英灵剑或骨棒的挥砍范围缺失或停在旧值", function()
    local host = load("host")
    host.scale[1], host.scale[10], host.offset[10] = 1.04, 2.29, 18.5
    local client = load("client", {})
    local scale, offset = client.scale, client.offset
    scale[3] = 2.19  -- Host 已经没有的旧值
    swing(client).set(copy(swing(host).get()))
    -- 原 Mod 的闭包捕获的是这两张表本身，只能原地写回
    local liveScale, liveOffset = client.hooks.swingTables()
    spec.equal(liveScale, scale)
    spec.equal(liveOffset, offset)
    spec.equal(scale[1], 1.04)
    spec.equal(scale[10], 2.29)
    spec.equal(offset[10], 18.5)
    spec.equal(scale[3], nil)
    host.scale[10] = 1.5
    swing(client).set(copy(swing(host).get()))
    spec.equal(scale[10], 1.5)
  end)

  spec.case("Host 还没有记录近战缩放时同步出错", function()
    local host = load("host")
    local client = load("client", {})
    swing(client).set(copy(swing(host).get()))
    spec.equal(next(client.scale), nil)
    spec.equal(next(client.offset), nil)
    if swing(client).reset then
      client.scale[10] = 2
      swing(client).reset()
      spec.equal(next(client.scale), nil)
    end
  end)

  spec.case("牵引光束模式下客机认不出瞄准激光，贴图没有替换", function()
    local env = load("client", {})
    for name, kind in pairs({ isRvBeam = "bool", rvBeamMode = "int" }) do
      local entry = assert(env.declared.EntityData[name], "没有声明 EntityData " .. name)
      spec.equal(entry.filter.type, env.game.env.EntityType.ENTITY_LASER)
      spec.equal(entry.type, kind)
    end
  end)

  spec.case("牵引光束模式下客机推进或改写了瞄准激光", function()
    local client = load("client", {})
    client.hooks.adoptBeamLaser({})
    spec.equal(#client.adopted, 0)
    local host = load("host")
    local laser = {}
    host.hooks.adoptBeamLaser(laser)
    spec.equal(host.adopted[1], laser)
  end)

  spec.case("单机时兼容 Mod 改动了原 Mod 的钩子", function()
    local env = load(nil)
    for name, fn in pairs(env.hooks) do spec.equal(fn, env.before[name]) end
    for name, fn in pairs(env.before) do spec.equal(env.hooks[name], fn) end
  end)
end
