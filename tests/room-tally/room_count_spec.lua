return function(spec)
  local function fixture()
    local host, client = spec.game(), spec.game()
    host:load(spec.fixture .. "/main.lua")
    client:load(spec.fixture .. "/main.lua")
    local hostMod = host.mods["Phase 1 Room Tally"]
    local clientMod = client.mods["Phase 1 Room Tally"]
    local sync
    host.env.IsaacCS = {
      api = 2, _isaaccs = { native = true }, Declare = function() end,
      WhenModLoaded = function(name, bind)
        spec.equal(name, hostMod.Name)
        bind(hostMod)
      end,
      State = function(mod, name, opts)
        spec.equal(mod, hostMod)
        spec.equal(name, "rooms")
        spec.equal(opts.type, "int")
        spec.equal(opts.rate, "low")
        sync = function()
          local value
          if opts.get then value = opts.get() else value = hostMod[name] end
          if opts.set then opts.set(value) else clientMod[name] = value end
        end
      end,
    }
    host.env.include("main")
    assert(sync, "room counter has no State declaration")
    return host, client, sync
  end

  spec.case("客机计数停在初值", function()
    local host, client, sync = fixture()
    host:fire("MC_POST_GAME_STARTED")
    host:fire("MC_POST_NEW_ROOM")
    sync()
    client:fire("MC_POST_RENDER")
    spec.equal(client.text[1], "Rooms: 1")
  end)

  spec.case("换层后双方计数不一致", function()
    local host, client, sync = fixture()
    host:fire("MC_POST_GAME_STARTED")
    host:fire("MC_POST_NEW_ROOM")
    sync()
    host:fire("MC_POST_NEW_LEVEL")
    host:fire("MC_POST_NEW_ROOM")
    sync()
    sync() -- A repeated baseline must leave the same HUD value.
    host:fire("MC_POST_RENDER")
    client:fire("MC_POST_RENDER")
    spec.equal(host.text[1], "Rooms: 2")
    spec.equal(client.text[1], host.text[1])
  end)
end
