---@meta

---Game globals used in the adaptation workspace. Extend with the game API as needed.
---@param name string
---@return any
function include(name) end

---@param name string
---@param api integer
---@return table
function RegisterMod(name, api) end

---Vanilla entity types used in entity filters. Values match tools/phase2/game.lua.
---@enum EntityType
EntityType = {
  ENTITY_NULL = 0,
  ENTITY_PLAYER = 1,
  ENTITY_TEAR = 2,
  ENTITY_FAMILIAR = 3,
  ENTITY_BOMB = 4,
  ENTITY_PICKUP = 5,
  ENTITY_SLOT = 6,
  ENTITY_LASER = 7,
  ENTITY_KNIFE = 8,
  ENTITY_PROJECTILE = 9,
  ENTITY_EFFECT = 1000,
}

Isaac = {}
---@param category string
---@param key string
---@return string?
function Isaac.GetString(category, key) end

---@class Entity
---@class EntityPlayer: Entity
local Player = {}
---@return integer
function Player:GetPlayerType() end
---@return string
function Player:GetName() end

---@class IsaacPlayerConfig
local PlayerConfig = {}
---@return string
function PlayerConfig:GetName() end

EntityConfig = {}
---@param playerType integer
---@return IsaacPlayerConfig?
function EntityConfig.GetPlayer(playerType) end
