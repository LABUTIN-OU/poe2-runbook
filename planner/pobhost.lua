-- SPDX-License-Identifier: GPL-3.0-only
-- Copyright © 2026 Sergei Labutin
-- Additional terms under GPL-3.0 section 7: see NOTICE.md
-- Чем программа открывает Path of Building и о чём его спрашивает (pobhost.py, Lua.boot). Строка «--== ИМЯ» начинает новый кусок:
-- куски запускаются по одному, по порядку.

--== FENCE
-- что счёту разрешено (описание — в pobhost.py): файлы — из архива, записи, процессов и окружения нет
local read, open_utf8 = __read, __utf8; __read, __utf8 = nil, nil
local function where(name)
    local out = {}
    for part in ("src/" .. tostring(name):gsub("\\", "/")):gmatch("[^/]+") do
        if part == ".." then out[#out] = nil elseif part ~= "." then out[#out + 1] = part end
    end
    return table.concat(out, "/")
end
local function chunk(path, name)
    local text = read(path)
    if not text then return nil, name .. ": No such file or directory" end
    return loadstring((text:gsub("^\239\187\191", ""):gsub("^#[^\n]*", "")), "@" .. name)
end
local File = {}; File.__index = File
function File:read(what)
    if what == "*a" or what == "a" then local s = self.text:sub(self.at); self.at = #self.text + 1; return s end
    if type(what) == "number" then
        if self.at > #self.text then return nil end
        local s = self.text:sub(self.at, self.at + what - 1); self.at = self.at + what; return s
    end
    if self.at > #self.text then return nil end
    local a = self.text:find("\n", self.at, true) or #self.text + 1
    local s = self.text:sub(self.at, a - 1); self.at = a + 1; return (s:gsub("\r$", ""))
end
function File:lines() return function() return self:read("*l") end end
function File:seek(whence, by)
    local base = whence == "set" and 1 or whence == "end" and #self.text + 1 or self.at
    self.at = base + (by or 0); return self.at - 1
end
function File:close() return true end
io.open = function(name, mode)
    if mode and mode:find("[wa+]") then return nil, tostring(name) .. ": read only" end
    local text = read(where(name))
    if not text then return nil, tostring(name) .. ": No such file or directory", 2 end
    return setmetatable({ text = text, at = 1 }, File)
end
io.lines = function(name) local f = assert(io.open(name)); return f:lines() end
io.read = function() return nil end
io.popen, io.output, io.input, io.tmpfile, io.write, io.stdin, io.stdout, io.stderr = nil
os.execute, os.remove, os.rename, os.tmpname, os.exit = nil
os.getenv = function() return nil end
loadfile = function(name) return chunk(where(name), tostring(name)) end
dofile = function(name) return assert(loadfile(name))() end
package.loadlib = nil
package.path, package.cpath = "", ""
-- библиотеки LuaJIT, что ходят в память и в Windows мимо Lua
for _, name in ipairs({ "ffi", "string.buffer", "jit.util", "jit.profile" }) do package.preload[name], package.loaded[name] = nil, nil end
debug = { traceback = debug.traceback, getinfo = debug.getinfo }
package.loaded.debug = debug
package.preload["lua-utf8"] = open_utf8
-- без чего счёт не открывается, хотя урону оно не нужно: обмен сборками, вход на сайт игры, торговля (packaging/pobcore.py, SKIP)
for name, got in pairs({ base64 = { encode = tostring, decode = tostring }, sha2 = {}, ["Data.TradeSiteStats"] = {} }) do
    package.preload[name] = function() return got end
end
table.insert(package.loaders, 2, function(name)
    local path = name:gsub("%.", "/")
    for _, at in ipairs({ "src/" .. path .. ".lua", "runtime/lua/" .. path .. ".lua", "runtime/lua/" .. path .. "/init.lua" }) do
        local got, err = chunk(at, at)
        if got then return got end
        if not err:find("No such file or directory", 1, true) then error(err, 0) end
    end
    return "\n\tno file in the archive: " .. path
end)
for i = #package.loaders, 3, -1 do package.loaders[i] = nil end
local said = {}
print = function(...)
    local t = { ... }
    for i = 1, select("#", ...) do t[i] = tostring(t[i]) end
    said[#said + 1] = table.concat(t, " ")
    if #said > 200 then table.remove(said, 1) end
end
function __said() return table.concat(said, "\n") end
-- память: счёт просит сборщик ждать, пока мусора станет вчетверо больше живого; нам важнее не держать лишнего
local collect = collectgarbage
collectgarbage = function(what, by)
    if what == "setpause" or what == "setstepmul" then return 0 end
    return collect(what, by)
end
collect("setpause", 190); collect("setstepmul", 400)
__collect = collect
arg = {}

--== OWN
-- строки игры, которых Path of Building не знает, — по правилам программы (knowledge/damage-rules.json, lines): счёт читает их
-- раньше своих. line — строка с # на месте чисел, mods — что она даёт; ends — конец строки: остальное счёт читает сам, а даёт она
-- только долю per. STATE + имя + число — состояние боя, которое правило задаёт своей цели («на цели 10 проколов»). allies — умение,
-- чей бафф игра даёт и союзникам, а счёт — одному герою (кусок ASK)
local json = require("dkjson")
local STATE = "Runbook: "
local lines, ends = {}, {}
for _, x in ipairs(json.decode(OWN_LINES)) do
    if x.ends then ends[#ends + 1] = x elseif x.line then
        local like = x.line:gsub("[%^%$%(%)%%%.%[%]%*%+%-%?]", "%%%0"):gsub("#", "([%%d%%.]+)")
        lines[#lines + 1] = { like = "^" .. like .. "$", mods = x.mods }
    end
end
local function made(x, nums)
    local tags, words = {}, 0
    if x["if"] then tags[1] = { type = "Condition", var = x["if"] } end
    if x.per then
        local most = tonumber(nums[x.most or 0])
        tags[#tags + 1] = { type = "Multiplier", var = x.per, limit = most, limitTotal = most and true or nil }
    end
    for _, word in ipairs(x.keywords or {}) do words = words + KeywordFlag[word] end
    return modLib.createMod(x.name, x.type, (tonumber(nums[1]) or 0) * (x.times or 1), "", 0, words, unpack(tags))
end
local function own(line, parse)
    if line:sub(1, #STATE) == STATE then
        local skill, level = line:match("^grants ([%w_]+) (%d+)$", #STATE + 1)
        if skill then
            return data.skills[skill] and { modLib.createMod("ExtraSkill", "LIST", { skillId = skill, level = tonumber(level) }, "") }
        end
        local name, value = line:match("^(%a+) ([%d%.]+)$", #STATE + 1)
        if not name then return nil end
        return { modLib.createMod("Multiplier:" .. name, "BASE", tonumber(value), ""), modLib.createMod("Condition:" .. name, "FLAG", true, "") }
    end
    for _, x in ipairs(lines) do
        local nums = { line:match(x.like) }
        if nums[1] then
            local out = {}
            for i, m in ipairs(x.mods) do out[i] = made(m, nums) end
            return out
        end
    end
    for _, x in ipairs(ends) do
        if #line > #x.ends and line:sub(-#x.ends) == x.ends then
            local mods, extra = parse(line:sub(1, -#x.ends - 1))
            if not mods or extra then return nil end
            for _, m in ipairs(mods) do
                if type(m.value) ~= "number" then return nil end
                m.value = m.value / 100
                m[#m + 1] = { type = "Multiplier", var = x.per }
            end
            return mods
        end
    end
end
local real = loadfile
loadfile = function(name)
    local got, why = real(name)
    if not got or not tostring(name):find("ModParser", 1, true) then return got, why end
    return function(...)
        local parse, cache = got(...)
        return function(line, ...)
            local mine = type(line) == "string" and own(line, parse)
            if mine then return mine end
            return parse(line, ...)
        end, cache
    end
end

--== SPARE
-- списки уникальных и редких предметов Path of Building строит для своего окна; счёту они не нужны. Обновлений он не ищет: его
-- версию ставит программа
local real = dofile
dofile = function(name)
    local got = real(name)
    if name == "Launch.lua" then
        dofile = real
        launch.CheckForUpdate = function(self) self.lastUpdateCheck = GetTime() end
        local start = launch.OnInit
        launch.OnInit = function(self)
            start(self)
            local m = self.main
            if m and m.onFrameFuncs then m.onFrameFuncs["LoadItems"] = nil end
        end
    end
    return got
end

--== ASK
-- вопросы программы к открытому счёту: герой, его умения, «что будет, если…». Все слова игрока приходят строками JSON
local json = require("dkjson")
local R = {}; __runbook = R
local calcs, config, itemsTab, skillsTab, spec
local LIMIT, FIRST = 3000, 900000       -- сколько разобранных предметов помнить; с какого номера класть предметы вопроса
local parsed, count = {}, 0

-- бафф, который по словам игры получают и союзники героя (lines: allies — id умения)
for _, x in ipairs(json.decode(OWN_LINES)) do
    for _, set in ipairs(x.allies and data.skills[x.allies] and data.skills[x.allies].statSets or {}) do
        for _, mods in pairs(set.statMap or {}) do
            for _, mod in ipairs(mods) do
                for _, tag in ipairs(mod) do
                    if tag.type == "GlobalEffect" and tag.effectType == "Buff" then tag.applyMinions = true end
                end
            end
        end
    end
end

local function item_of(text)
    local got = parsed[text]
    if got == nil then
        if count >= LIMIT then parsed, count = {}, 0 end
        got = new("Item"):Item(text)
        if not got.base then got = false end
        parsed[text] = got; count = count + 1
    end
    return got
end

-- строки предмета, которых счёт не понял (целиком или частью)
local function strange(item)
    local out = {}
    for _, list in ipairs({ "enchantModLines", "runeModLines", "implicitModLines", "explicitModLines" }) do
        for _, line in ipairs(item[list] or {}) do
            if line.extra then out[#out + 1] = line.line end
        end
    end
    return out
end

-- какая доля урона вида kind проходит через защиту цели: у умения, что им бьёт, — как посчитал счёт, у остальных — так же
local function taken(env, kind)
    local out, db = env.player.output, env.enemyDB
    local name = kind .. "EffMult"
    local got = out[name] or out.MainHand and out.MainHand[name] or out.OffHand and out.OffHand[name]
    if got then return got end
    local less = kind == "Physical" and db:Sum("BASE", nil, "PhysicalDamageReduction")
        + calcs.armourReductionF(math.max(calcLib.val(db, "Armour"), 0), out.AverageDamage or 0) or db:Sum("BASE", nil, kind .. "Resist")
    return (1 + db:Sum("INC", nil, "DamageTaken", kind .. "DamageTaken") / 100) * db:More(nil, "DamageTaken", kind .. "DamageTaken")
        * (1 - math.min(less, 90) / 100)
end

-- перезарядка другого умения героя (beside — его цель): считать ради неё одной его целиком незачем
local function cooldown(env, beside)
    for _, skill in ipairs(beside and env.player.activeSkillList or {}) do
        if skill.activeEffect.srcInstance == beside.gem and skill.activeEffect.grantedEffect.id == beside.id and skill.skillData.cooldown then
            return (calcSkillCooldown(skill.skillModList, skill.skillCfg, skill.skillData))
        end
    end
end

-- яд и кровотечение двух оружий. Урон в секунду со всех рук счёт складывает в Total…; в самом PoisonDPS, когда стаков на цели меньше их
-- предела, у него остаётся почти одна слабая рука
local BOTH = { PoisonDPS = "TotalPoisonDPS", BleedDPS = "TotalBleedDPS" }

-- числа умения по именам fields: число счёта или своё — «INC:имя» и «BASE:имя» (сумма свойств умения), «taken:вид», «is:условие»,
-- «beside:Cooldown» — перезарядка умения beside
local function harvest(output, fields, env, beside)
    local out = {}
    for i, name in ipairs(fields) do
        local v
        local kind, what = name:match("^(%a+):(%a+)$")
        if not kind then
            v = output and (output[BOTH[name]] or output[name])
        elseif env and kind == "taken" then
            v = taken(env, what)
        elseif env and kind == "is" then
            v = env.player.modDB.conditions[what]
        elseif env and kind == "beside" then
            v = cooldown(env, beside)
        elseif env then
            local main = env.player.mainSkill
            v = main.skillModList:Sum(kind, main.skillCfg, what)
        end
        if v == true then v = 1 end
        if type(v) ~= "number" or v ~= v or v == math.huge or v == -math.huge then v = 0 end
        out[i] = v
    end
    return out
end

-- числа цели aim: group, skill, id, part — умение героя и его часть, gem — его камень; у приказа ещё call — номер умения у приспешника
-- и turn — часть того умения; dot — часть, которую её удар накладывает на цель (урон со временем): она идёт, пока длится и пока герой не
-- наложит её заново
local function measure(aim, fields, override, beside)
    local group, gem = skillsTab.socketGroupList[aim.group], aim.gem
    local was, set, call, turns = group.mainActiveSkill, gem.statSet, gem.skillMinionSkill, gem.skillMinionSkillStatSetIndexLookup
    build.mainSocketGroup, group.mainActiveSkill = aim.group, aim.skill
    if aim.call then
        gem.skillMinionSkill, gem.skillMinionSkillStatSetIndexLookup = aim.call, { [aim.id] = { [aim.call] = aim.turn } }
    end
    local function run(part)
        gem.statSet = { [aim.id] = part }
        local env = calcs.initEnv(build, "CALCULATOR", override)
        env.override, env.triggerSourceCache = override, {}
        local main = env.player.mainSkill
        if not main or main.activeEffect.grantedEffect.id ~= aim.id then return nil end
        calcs.perform(env, true)
        return env
    end
    local fine, env, dot = pcall(function()
        local env = run(aim.part)
        return env, env and aim.dot and run(aim.dot)
    end)
    group.mainActiveSkill, gem.statSet, gem.skillMinionSkill, gem.skillMinionSkillStatSetIndexLookup = was, set, call, turns
    if not fine then error(env, 0) end
    local main = env and env.player.mainSkill
    -- предмет сняли — умения, что он давал, нет, а счёт его всё равно считает: оно сейчас главное
    if not main or ((main.activeEffect.statSet or {}).skillFlags or {}).disable or not group.enabled then return nil end
    if dot then
        local out, more = env.player.output, dot.player.output
        local on = (more.Duration or 0) * (more.Speed or 0)
        out.TotalDotDPS = (out.TotalDotDPS or 0) + (more.TotalDot or 0) * (on > 0 and math.min(1, on) or 1)
    end
    return { hero = harvest(env.player.output, fields, env, beside), minion = env.minion and harvest(env.minion.output, fields) or nil,
             acts = group.sourceItem and main.skillData.triggered and 1 or nil,
             average = main.skillData.showAverage and 1 or nil, count = calcs.getActiveSkillCount(main) }
end

-- какую часть умения effect его часть part накладывает на цель своим ударом: метки таких частей — R.lasting
local function dot_of(effect, part)
    for n, set in ipairs(effect.statSets) do
        if R.lasting[set.label or ""] then return n ~= part and n or nil end
    end
end

-- свойства игры names у части set умения skill — с его камнями поддержки: {имя: число}
local function traits(skill, set, names)
    local want, out = {}, {}
    for _, name in ipairs(names) do want[name] = true end
    for _, effect in ipairs(skill.effectList) do
        local own = effect == skill.activeEffect and set or effect.grantedEffect.statSets and effect.grantedEffect.statSets[1]
        for name, v in pairs(own and calcLib.buildSkillInstanceStats(effect, effect.grantedEffect, own) or {}) do
            if want[name] then out[name] = (out[name] or 0) + v end
        end
    end
    return out
end

-- own — числа умения (measure): чары, которые предмет велит применять не герою, а самим («при критическом ударе»), — тоже Triggered, хотя
-- у самих чар такого рода нет
local function types_of(skill, own)
    local out = {}
    for name, id in pairs(SkillType) do
        if skill.skillTypes[id] or own.acts and id == SkillType.Triggered then out[#out + 1] = name end
    end
    return out
end

-- умения предметов, когда в местах worn ({место: предмет или false}) надето другое: список умений сам счёт перестраивает, только
-- когда героя открывают. Прежнее умение, если его даёт и новый предмет, — с его уровнем, а не даёт — уходит вместе с прежним. Новое,
-- что действует само и духа не занимает, герой включит; у героя, что бьёт чарами (spells), в ответе и чары нового предмета: какие из них
-- срабатывают сами, скажет их род (types_of). Камни поддержки ушедшего умения игрок оставит в нём же, если его даёт предмет другого места, или переставит в новые чары. Группа нового умения —
-- последней (номера остальных у целей прежние). set — чем менять запись с возвратом. Ответ — номера новых групп и тех, где у умения
-- другой уровень: чары и приспешники, что прежде почти ничего не давали, теперь могут дать много
local function granted(worn, set, spells)
    local list, out, have, kept, freed = skillsTab.socketGroupList, {}, {}, {}, {}
    local function spell(skill)
        local effect = build.data.skills[skill.skillId]
        return spells and effect and effect.skillTypes[SkillType.Spell]
    end
    for i, group in ipairs(list) do
        local slot = group.sourceItem and group.slot
        local item = slot and worn[slot]
        if item ~= nil and slot then
            local gem, given = group.gemList[1], nil
            for _, skill in ipairs(item and item.grantedSkills or {}) do
                if skill.skillId == gem.skillId then given = skill end
            end
            have[slot .. gem.skillId] = true
            if given then
                local minion = build.data.skills[gem.skillId].skillTypes[SkillType.Minion]
                if (minion or spell(given)) and given.level ~= gem.sourceLevel then out[#out + 1] = i end
                set(gem, "sourceLevel", given.level)
            else
                set(group, "enabled", false)
                if #group.gemList > 1 then
                    kept[gem.skillId] = group.gemList
                    freed[slot] = group.gemList
                end
            end
        end
    end
    for slot, item in pairs(worn) do
        for _, skill in ipairs(item and item.grantedSkills or {}) do
            local effect = build.data.skills[skill.skillId]
            local level = effect and (effect.levels[skill.level] or effect.levels[#effect.levels])
            local many
            if effect and effect.skillTypes[SkillType.MultipleReservation] then
                local stats = calcLib.buildSkillInstanceStats({ level = skill.level, quality = 0 }, effect, effect.statSets[1])
                many = math.min(stats.skill_desired_initial_amount or 1, stats.first_X_minions_have_0_base_spirit_reservation or 0)
            end
            local free = level and (skill.noReservation or many and many > 0
                or not many and not level.spiritReservationFlat and not level.spiritReservationPercent)
            if free and (effect.skillTypes[SkillType.Persistent] or spell(skill)) and not have[slot .. skill.skillId] then
                have[slot .. skill.skillId] = true
                local gem = { skillId = skill.skillId, nameSpec = "", level = skill.level, sourceLevel = skill.level, fromItem = true, quality = 0,
                    enabled = true, count = 1, enableGlobal1 = true, enableGlobal2 = true, corruptLevel = 0, statSet = {}, statSetCalcs = {},
                    noSupports = skill.noSupports, noReservation = skill.noReservation, triggered = skill.triggered }
                local group = { label = "", enabled = true, gemList = { gem }, source = item.modSource, slot = slot, sourceItem = item,
                    noSupports = skill.noSupports, groupCount = many }
                local cast = spell(skill) and not effect.skillTypes[SkillType.Triggered] and not skill.triggered
                local gems = not skill.noSupports and (kept[skill.skillId] or cast and freed[slot]) or {}
                for n = 2, #gems do group.gemList[n] = copyTable(gems[n], true) end
                skillsTab:ProcessSocketGroup(group)
                set(list, #list + 1, group)
                out[#out + 1] = #list
            end
        end
    end
    return out
end

-- открыть героя (XML) и рассказать о нём: умения, что наносят урон, со всеми их частями, и что осталось непонятым
function R.open(q)
    launch.promptMsg = nil
    loadBuildFromXML(q.xml, "hero")
    if launch.promptMsg then local why = launch.promptMsg; launch.promptMsg = nil; error(why, 0) end
    -- узлы, что у героя есть, а счёт их не взял: к ним нет пути (узел с амулета, узлы вокруг самоцвета)
    local more
    local function take()
        local tree = build.spec
        for _, id in ipairs(q.nodes or {}) do
            local node = tree.nodes[id]
            if node and not tree.allocNodes[id] then
                node.alloc, node.allocMode, tree.allocNodes[id], more = true, 0, node, true
            end
        end
    end
    take()
    if more then build.buildFlag = true; runCallback("OnFrame"); more = nil; take(); more = nil end
    R.take = take
    -- камни поддержки в умениях предметов и узлов: сами умения счёт добавил только что
    for _, x in ipairs(q.granted or {}) do
        local mine = {}
        for _, id in ipairs(x.ids) do mine[id] = true end
        for _, group in ipairs(build.skillsTab.socketGroupList) do
            local gem = group.source and group.gemList[1]
            if gem and mine[gem.skillId] and x.minion then gem.skillMinion = x.minion end
            if gem and mine[gem.skillId] and not group.noSupports and #group.gemList == 1 then
                for _, s in ipairs(x.supports) do
                    local one = build.data.gems[s.id]
                    group.gemList[#group.gemList + 1] = { gemId = s.id, skillId = one.grantedEffectId, nameSpec = one.name, level = s.level, quality = 0,
                        enabled = true, enableGlobal1 = true, count = 1, statSet = {}, statSetCalcs = {} }
                    more = true
                end
                build.skillsTab:ProcessSocketGroup(group)
                group.label = x.label
                break
            end
        end
    end
    if more then build.buildFlag = true; runCallback("OnFrame") end
    calcs, config, itemsTab, skillsTab, spec = build.calcsTab.calcs, build.configTab, build.itemsTab, build.skillsTab, build.spec
    parsed, count = {}, 0
    R.mods, R.aims, R.lasting = config.modList, {}, {}
    for _, label in ipairs(q.lasting or {}) do R.lasting[label] = true end
    local out = { skills = {}, items = {}, stats = harvest(build.calcsTab.mainOutput, q.stats or {}) }
    local seen, calls = {}, {}
    for _, x in ipairs(q.granted or {}) do
        if x.call then calls[x.call] = x end                -- умение приспешника -> приказ героя, что его вызывает
    end
    for i, group in ipairs(skillsTab.socketGroupList) do
        for k, skill in ipairs(group.enabled and group.displaySkillList or {}) do
            local effect = skill.activeEffect.grantedEffect
            local gem = skill.activeEffect.srcInstance
            local function add(aim, id, title, part, label, set, time)
                aim.group, aim.skill, aim.id, aim.gem = i, k, effect.id, gem
                local name = table.concat({ id, part, group.source or group.label or "" }, "|")
                seen[name] = (seen[name] or 0) + 1
                if seen[name] > 1 then name = name .. "|" .. seen[name] end
                R.aims[name] = aim
                local got = not q.again and measure(aim, q.fields, {})
                if got then
                    out.skills[#out.skills + 1] = { aim = name, id = id, name = title, part = part, label = label, time = time,
                        key = group.source and "" or group.label, source = group.source, slot = group.sourceItem and group.slot, types = types_of(skill, got),
                        traits = traits(skill, set, q.traits or {}), got = got }
                end
            end
            -- кто бьёт только по приказу (джинны), у того целей столько, сколько у героя приказов: сам счёт взял бы первое его умение
            local ordered = gem and skill.skillTypes[SkillType.CommandableMinion] and skill.skillTypes[SkillType.MinionsAreUndamagable]
            local parts = gem and effect.statSets
            for n, one in ipairs(ordered and skill.minion and skill.minion.activeSkillList or {}) do
                local own = one.activeEffect.grantedEffect
                local x = calls[own.id]
                for turn, set in ipairs(x and own.statSets or {}) do
                    add({ part = 1, call = n, turn = turn }, x.ids[1], own.name, turn, set.label, effect.statSets[1], x.time)
                    parts = nil
                end
            end
            for part, set in ipairs(parts or {}) do
                add({ part = part, dot = dot_of(effect, part) }, effect.id, effect.name, part, set.label, set)
            end
        end
    end
    for _, group in ipairs(skillsTab.socketGroupList) do
        for _, gem in ipairs(group.gemList) do
            if not gem.gemData and not gem.grantedEffect then out.missing = out.missing or {}; out.missing[#out.missing + 1] = tostring(group.label) end
        end
    end
    for id, item in pairs(itemsTab.items) do
        if type(id) == "number" then out.items[tostring(id)] = { base = item.base and 1 or 0, strange = strange(item) } end
    end
    return out
end

-- строки героя: его собственные (base), строки варианта (plus) и строки, нужные одной цели вопроса (own)
local function with_lines(plus, own, base)
    base = base or R.mods
    if #plus + #own == 0 then return base, {} end
    local list, lost = new("ModList"):ModList(), {}
    list:AddList(base)
    for _, lines in ipairs({ plus, own }) do
        for _, line in ipairs(lines) do
            local mods, extra = modLib.parseMod(line)
            if mods and not extra then
                for i = 1, #mods do list:AddMod(modLib.setSource(mods[i], "Custom")) end
            else
                lost[#lost + 1] = line
            end
        end
    end
    return list, lost
end

-- поставить герою другую цель: foe — условия счёта (Config) по именам. Строки самого героя от неё не зависят, поэтому меняются
-- только свойства цели и её уровень; set — чем менять запись с возвратом
local function against(foe, set)
    local input, was, level = config.input, {}, config.enemyLevel
    for name, value in pairs(foe) do was[#was + 1] = { name, input[name] }; input[name] = value end
    local mods, enemy = config.modList, config.enemyModList
    local ok, why = pcall(config.BuildModList, config)
    local new, at = config.enemyModList, config.enemyLevel
    for _, x in ipairs(was) do input[x[1]] = x[2] end           -- и когда не вышло: следующий вопрос — о прежней цели
    config.modList, config.enemyModList, config.enemyLevel = mods, enemy, level
    if not ok then error(why, 0) end
    set(config, "enemyModList", new)
    set(config, "enemyLevel", at)
end

-- герой позже (later): узлы, которых у него ещё нет, — в override, уровень его и камней — на месте; set — чем менять запись с возвратом
local function grown(later, override, set)
    set(build, "characterLevel", math.min(build.characterLevel + later.levels, 100))
    override.addNodes = {}
    for _, id in ipairs(later.nodes) do
        if spec.nodes[id] and not spec.allocNodes[id] then override.addNodes[spec.nodes[id]] = true end
    end
    for _, x in ipairs(later.gems) do
        for _, group in ipairs(skillsTab.socketGroupList) do
            if not group.source and group.label == x[1] then set(group.gemList[1], "level", x[2]) end
        end
    end
end

-- aims — [[цель, строки только для неё, цель, чья нужна перезарядка]]; варианты: swap — {место: текст предмета или false}, nodes — то же для гнёзд дерева,
-- plus — ещё строки героя, foe — цель: {условие счёта: число} (уровень, броня, сопротивления), без неё — та, с которой героя открыли,
-- later — герой позже: levels — на сколько уровней выше, nodes — какие узлы взял, gems — [[умение (его номер у программы), уровень камня]].
-- spare — спросить у этого варианта и цели q.spare. Ответ: got — числа целей (за ними — запасных), more — приспешники и чары новых
-- предметов (умения, как в open)
function R.ask(q)
    local out = {}
    -- исторический самоцвет меняет сами узлы вокруг себя: с ним и без него дерево — разное
    local function historic(id)
        local item = itemsTab.items[spec.jewels[id] or 0]
        return item and item.jewelData and item.jewelData.conqueredBy ~= nil
    end
    for v, x in ipairs(q.variants) do
        local undo, n, lost, got, more, regrow, worn, override = {}, 0, nil, {}, {}, false, {}, {}
        local function set(where, key, value)
            undo[#undo + 1] = { where, key, where[key] }
            where[key] = value
        end
        -- в гнёздах другое: что самоцветы дают узлам вокруг, счёт помнит с прошлого раза, и первый узел он взял бы по-старому
        local function around()
            if not x.nodes then return end
            GlobalCache.cachedData.CALCULATOR.radiusJewelData = nil
            if regrow then spec:BuildAllDependsAndPaths(); R.take() end
        end
        -- положить предмет text (false — ничего) туда, где счёт помнит его номер: places — {таблица, ключ}; empty — что пишут, когда предмета нет
        local function put(text, places)
            local item = text and item_of(text)
            if text and not item then return false end
            n = n + 1
            if item then itemsTab.items[FIRST + n] = item end
            for _, at in ipairs(places) do set(at[1], at[2], item and FIRST + n or at.empty) end
            return true
        end
        local ok, why = pcall(function()
            if x.foe then against(x.foe, set) end
            if x.later then grown(x.later, override, set) end
            for slot, text in pairs(x.swap or {}) do
                local at = itemsTab.slots[slot]
                if not at or not put(text, { { at, "selItemId", empty = 0 } }) then return "base" end
                worn[slot] = text and item_of(text)
            end
            for node, text in pairs(x.nodes or {}) do
                -- самоцвет гнезда счёт берёт из его места, а узлы вокруг — по записи дерева
                local id = tonumber(node)
                local at = id and itemsTab.sockets[id]
                regrow = regrow or at and historic(id)
                if not at or not put(text, { { at, "selItemId", empty = 0 }, { spec.jewels, id } }) then return "base" end
                regrow = regrow or historic(id)
            end
            around()
            local new, aimed = granted(worn, set, q.spells), {}
            for _, aims in ipairs({ q.aims, x.spare and q.spare or {} }) do
                for _, a in ipairs(aims) do
                    local aim = R.aims[a[1]]
                    config.modList, lost = with_lines(x.plus or {}, a[2])
                    got[#got + 1] = aim and measure(aim, q.fields, override, a[3] and R.aims[a[3]]) or false
                    if aim then aimed[aim.group] = true end
                end
            end
            for _, i in ipairs(new) do
                local gem = skillsTab.socketGroupList[i].gemList[1]
                local effect = build.data.skills[gem.skillId]
                config.modList = with_lines(x.plus or {}, {})
                local hits = not aimed[i] and (effect.skillTypes[SkillType.Minion] or effect.skillTypes[SkillType.Spell])
                for part, one in ipairs(hits and effect.statSets or {}) do
                    local own = measure({ group = i, skill = 1, part = part, id = gem.skillId, gem = gem, dot = dot_of(effect, part) }, q.fields, override)
                    if own then
                        more[#more + 1] = { id = gem.skillId, name = effect.name, source = tostring(i), label = one.label, types = types_of(effect, own), got = own }
                    end
                end
            end
        end)
        config.modList = R.mods
        for i = #undo, 1, -1 do local u = undo[i]; u[1][u[2]] = u[3] end
        for i = 1, n do itemsTab.items[FIRST + i] = nil end
        around()
        out[v] = not ok and { why = tostring(why) } or why and { why = why }
            or { got = got, more = #more > 0 and more or nil, lost = lost and #lost > 0 and lost or nil }
    end
    return out
end

-- какие из строк q.lines (списки строк) счёт вообще спрашивает, когда считает цели q.aims (как в ask): все разом кладутся герою, и у каждой
-- отмечено, взял ли кто-нибудь её число (у строки с условием — выполнено ли оно) или снял с неё копию. Не спросил — урона она не меняет ни одна, ни
-- рядом с другими; спросил — может менять, это проверяют счётом. Ответ — номера спрошенных: сперва те, что спросил счёт самого
-- удара (hit), потом остальные (защита, запасы)
function R.scan(q)
    local marks, seen, hits, quiet, inside = {}, {}, {}, false, false
    local function see(n)
        seen[n] = true
        if inside then hits[n] = true end
    end
    local list = new("ModList"):ModList()
    list:AddList(R.mods)
    for n, lines in ipairs(q.lines) do
        for _, line in ipairs(lines) do
            local mods, extra = modLib.parseMod(line)
            for _, mod in ipairs(mods and not extra and mods or {}) do
                mod = modLib.setSource(copyTable(mod, true), "Custom")
                local value = mod.value
                mod.value, marks[mod] = nil, n
                setmetatable(mod, { __index = function(_, key)
                    if key == "value" then
                        if not quiet then see(n) end
                        return value
                    end
                end })
                list:AddMod(mod)
            end
        end
    end
    local was = {}
    for _, name in ipairs({ "ModStore", "ModDB", "ModList" }) do
        local class = common.classes[name]
        local real = class.EvalMod
        was[class] = { real, rawget(class, "EvalMod") }
        class.EvalMod = function(self, mod, cfg, limits)
            local n = marks[mod]
            if not n then return real(self, mod, cfg, limits) end
            local outer = quiet
            quiet = true
            local value = real(self, mod, cfg, limits)
            quiet = outer
            if value and value ~= 0 then see(n) end
            return value
        end
    end
    local copy = copyTable
    copyTable = function(tbl, ...)
        local n = marks[tbl]
        if not n then return copy(tbl, ...) end
        see(n)
        local out, outer = copy(tbl, ...), quiet
        quiet = true
        out.value = tbl.value
        quiet = outer
        return out
    end
    local offence = calcs.offence
    calcs.offence = function(...)
        inside = true
        offence(...)
        inside = false
    end
    local ok, why = pcall(function()
        for _, a in ipairs(q.aims) do
            config.modList = with_lines({}, a[2], list)
            measure(R.aims[a[1]], q.fields, {}, a[3] and R.aims[a[3]])
        end
    end)
    config.modList = R.mods
    calcs.offence, copyTable = offence, copy
    for class, x in pairs(was) do class.EvalMod = x[2] end
    if not ok then error(why, 0) end
    local out = { hit = {}, other = {} }
    for n in pairs(seen) do local box = hits[n] and out.hit or out.other; box[#box + 1] = n end
    table.sort(out.hit); table.sort(out.other)
    return out
end

-- что счёт понял в предметах и отдельных строках: предмет — непонятые строки (false — базы не знает), строка — понята ли
function R.read(q)
    local out = { items = {}, lines = {} }
    for i, text in ipairs(q.items or {}) do
        local item = item_of(text)
        out.items[i] = item and strange(item) or false
    end
    for i, line in ipairs(q.lines or {}) do
        local mods, extra = modLib.parseMod(line)
        out.lines[i] = mods and not extra and #mods > 0 and true or false
    end
    return out
end

-- монстр, о котором счёт знает, как часто он бьёт. Время атаки 0 — в таблицах игры его нет: счёт поделил бы на ноль и бил бы до своего
-- потолка, 30 раз в секунду. Такой монстр для программы незнаком, и она говорит об этом словами
local function timed(one)
    return one and (one.attackTime or 0) > 0
end

-- имена счёта: камни, умения, узлы, базы — чем переводить ключи программы
function R.names()
    local out = { gems = {}, skills = {}, nodes = {}, classes = {} }
    for id, gem in pairs(data.gems) do
        local one = { gem.gameId, gem.variantId, id, gem.grantedEffectId }
        out.gems[id:match("[^/]+$")] = one
        local other = gem.gameId:match("[^/]+$")
        if gem.variantId == other or not out.gems[other] then out.gems[other] = one end
    end
    -- chosen — умения, чьего монстра выбирает игрок: каким списком сборки он назван; monsters — сами монстры по именам: id, сколько
    -- процентов духа занимает, вид
    out.chosen, out.monsters = {}, {}
    local lists = { Companion = "BeastCompanion", Spectre = "Spectre" }
    for id, skill in pairs(data.skills) do
        out.skills[id] = 1
        if skill.minionList and not skill.minionList[1] then out.chosen[id] = lists[skill.name:match("^%a+")] end
    end
    for id in pairs(data.spectres) do
        local one = data.minions[id]
        if timed(one) then
            local rows = out.monsters[one.name] or {}
            rows[#rows + 1] = { id, one.companionReservation or 0, one.monsterCategory or "" }
            out.monsters[one.name] = rows
        end
    end
    local tree = main:LoadTree(latestTreeVersion)
    out.tree = latestTreeVersion
    for id, node in pairs(tree.nodes) do
        if node.stringId then out.nodes[node.stringId] = id end
    end
    for i, class in pairs(tree.classes) do
        local asc = {}
        for n, a in pairs(class.classes or class.ascendancies or {}) do asc[tostring(a.internalId or a.id or a.name)] = tonumber(n) or 0 end
        out.classes[class.name] = { class.integerId or i, asc }
    end
    return out
end

-- монстр, которого герой связал, а у счёта его нет (приручённый зверь, призрак): запись — из чисел игры (catalog/build_damage.py, bound),
-- тех же, из каких собраны и его собственные (Data/Spectres.lua), теми же полями. Свойства переводит его таблица статов; незнакомые он
-- пропускает и у своих. -> строка monsters (R.names). Ни одного умения монстра счёт не знает — бьёт за него обычным ударом игры
-- (MeleeAtAnimationSpeed, «Basic Attack»: 100% его урона), как и за двадцать своих («The Crowbell», «Faithful Archer»)
local HANDS = { Unarmed = "None", Warstaff = "Quarterstaff", Sceptre = "One Hand Mace" }
local tamed = {}
function R.tame(q)
    local one = data.spectres[q.id]
    if not timed(one) or tamed[q.id] then
        local share = function(x) return x > 0 and x / 100 or nil end           -- нуля в записях счёта не бывает: поля нет
        one = { name = q.name, limit = "ActiveSpectreLimit", skillList = q.skills, modList = {}, life = q.life / 100,
            damage = q.dmg / 100, damageSpread = q.spread / 100, attackTime = q.aspd / 1000, baseDamageIgnoresAttackSpeed = q.flat or nil,
            attackRange = q.range, critChance = q.crit, weaponType1 = HANDS[q.hand] or data.weaponTypeInfo[q.hand or ""] and q.hand or nil,
            energyShield = share(q.esLife), armour = share(q.armour), evasion = share(q.evasion),
            companionReservation = 3 * math.floor(math.sqrt(100 * q.xp)) / 10, spectreReservation = math.floor(50 * (q.xp / 100) ^ 0.75) }
        for _, name in ipairs({ "Fire", "Cold", "Lightning", "Chaos" }) do
            one[name:lower() .. "Resist"], one["companion" .. name .. "Resist"] = unpack(q.res[name:lower()])
        end
        for _, stat in ipairs(q.mods) do
            local map = data.skillStatMap[stat[1]] or {}
            for _, x in ipairs(map) do
                local by = x.name and map or x                                  -- группа — со своими множителями
                for _, mod in ipairs(x.name and { x } or x) do
                    if type(mod.value) ~= "table" then                          -- число внутри такой записи счёт теряет и у своих
                        mod = copyTable(mod)
                        mod.value = by.value or stat[2] * (by.mult or 1) / (by.div or 1) + (by.base or 0)
                        mod.source = "Minion:" .. q.name
                        one.modList[#one.modList + 1] = mod
                    end
                end
            end
        end
        data.spectres[q.id], data.minions[q.id], tamed[q.id] = one, one, true
    end
    return { q.id, one.companionReservation }
end

function __call(what, text)
    local q = json.decode(text)
    return json.encode(R[what](q))
end
