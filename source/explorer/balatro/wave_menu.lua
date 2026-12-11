-- WaveOS overlay for the PortMaster Balatro build.
local old = {}
for _, name in ipairs({'draw','update','gamepadpressed','joystickpressed','keypressed','mousepressed','mousemoved',
                        'gamepadreleased','joystickreleased','keyreleased','mousereleased','wheelmoved',
                        'touchpressed','touchreleased','touchmoved'}) do
    old[name] = love[name]
end
local active, tab, index, lastHome, firstTap = false, 'quick', 1, -10, -10
local saves = '/mnt/mmc/ports/balatro/saves/'
local helper = '/mnt/mmc/MUOS/theme/sourapple/explorer/balatro/mods.py'
local localMods, notice, task = {}, '', nil
local restartPending = false
local choices = {'Resume', 'Balatro options', 'Mods', 'Quit game'}
local quick = {'Volume', 'Brightness', 'Low power', 'Music'}
local tabOrder = {quick = 1, settings = 2, pause = 3, mods = 3, catalogue = 3}
local tabs = {'quick', 'settings', 'pause'}
local telemetry, nextSample = {}, 0
local feelInstalled = false
local function readPath(path)
    local file = io.open(path, 'r')
    if not file then return '' end
    local data = file:read('*l') or ''
    file:close()
    return data
end
local function feel()
    if feelInstalled or not G or not G.SETTINGS or not G.FUNCS or not G.FUNCS.play_cards_from_highlighted then return end
    feelInstalled = true
    G.SETTINGS.GAMESPEED = 1.75
    G.SETTINGS.screenshake = true
    local play = G.FUNCS.play_cards_from_highlighted
    G.FUNCS.play_cards_from_highlighted = function(...)
        if G.hand and G.hand.highlighted then
            for _, card in ipairs(G.hand.highlighted) do
                if card.juice_up then card:juice_up(.35,.15) end
            end
        end
        return play(...)
    end
end
local function quickAction(direction, row)
    local commands = {
        {left='volume-down', right='volume-up', a='mute'},
        {left='brightness-down', right='brightness-up'},
        {a='power'},
        {left='previous', right='next', a='music'},
    }
    local command=commands[row][direction]
    if command then
        local code='os.execute((...))'
        local file=love.filesystem.newFileData(code, 'wave-control.lua')
        local worker=love.thread.newThread(file)
        worker:start('/bin/sh /mnt/mmc/MUOS/theme/sourapple/explorer/wave-controls.sh '..command)
        _G.waveos_control_worker=worker
    end
end
local catalogue = {'Steamodded', 'Talisman', 'Cryptid', 'HandyBalatro'}
local font = {}
local function read(name)
    local file = io.open(saves..name, 'r')
    if not file then return '' end
    local data = file:read('*a')
    file:close()
    return data
end
local function reloadMods()
    localMods = {}
    local marker = io.open(saves..'wave-mods-restart', 'r')
    restartPending = marker ~= nil
    if marker then marker:close() end
    for name, state in read('wave-mods-index.txt'):gmatch('([^\t\n]+)\t([^\n]+)') do
        localMods[#localMods+1] = {name, state}
    end
    notice = read('wave-mods-result.txt'):gsub('%s+$', '')
end
local function quoted(value)
    return "'" .. value:gsub("'", "'\\''") .. "'"
end
local function run(command, name)
    if task and task:isRunning() then return end
    local line = 'python3 '..quoted(helper)..' '..quoted(command)..(name and (' '..quoted(name)) or '')
    task = love.thread.newThread(love.filesystem.newFileData('local command = ...; os.execute(command)', 'wave-task.lua'))
    task:start(line)
    notice = 'Working…'
end
local function rowValues()
    if tab == 'quick' then return {'Music'} end
    if tab == 'settings' then return quick end
    if tab == 'pause' then return choices end
    if tab == 'catalogue' then return catalogue end
    local labels = {'Browse and update mods'}
    if restartPending then labels[#labels+1] = 'Restart Balatro' end
    for _, row in ipairs(localMods) do labels[#labels+1] = row[1] end
    return labels
end
local function goBack()
    if tab == 'catalogue' then tab, index = 'mods', 1
    elseif tab == 'mods' then tab, index = 'pause', 3
    else active = false end
end
local function go(button)
    local list = rowValues()
    if button == 'leftshoulder' or button == 'rightshoulder' then
        local delta = button == 'leftshoulder' and -1 or 1
        tab, index = tabs[(tabOrder[tab] + delta - 1) % #tabs + 1], 1
    elseif (tab == 'quick' or tab == 'settings') and (button == 'dpleft' or button == 'dpright') then
        quickAction(button == 'dpleft' and 'left' or 'right', tab == 'quick' and 4 or index)
    elseif button == 'dpup' then index = (index - 2) % #list + 1
    elseif button == 'dpdown' then index = index % #list + 1
    elseif button == 'b' then goBack()
    elseif button == 'a' then
        if tab == 'quick' or tab == 'settings' then quickAction('a', tab == 'quick' and 4 or index)
        elseif tab == 'pause' then
            if index == 1 then active = false
            elseif index == 2 then
                active = false
                if old.keypressed then old.keypressed('escape', 'escape', false) end
            elseif index == 3 then
                tab, index = 'mods', 1
                run('list')
            elseif index == 4 then love.event.quit() end
        elseif tab == 'mods' then
            if index == 1 then tab, index = 'catalogue', 1
            elseif list[index] == 'Restart Balatro' then
                if not task or not task:isRunning() then love.event.quit(86) end
            elseif list[index] then run('toggle', list[index]) end
        elseif tab == 'catalogue' then run('install', list[index]) end
    end
end
local function home()
    local now = love.timer.getTime()
    if now - lastHome < .085 then return end
    lastHome = now
    if now - firstTap <= .58 then
        firstTap = -10
        active, tab, index = not active, 'quick', 1
    else
        firstTap = now
    end
end
function love.gamepadpressed(device, button)
    if button == 'guide' then return home() end
    if active then return go(button) end
    if old.gamepadpressed then return old.gamepadpressed(device, button) end
end
function love.joystickpressed(device, button)
    if device:getName() == 'muOS-Keys' and button == 13 then return home() end
    if not active and old.joystickpressed then return old.joystickpressed(device, button) end
end
function love.keypressed(key, ...)
    if key == 'f1' then return home() end
    if active then
        local buttons = {up='dpup',down='dpdown',left='dpleft',right='dpright',tab='rightshoulder',['return']='a',escape='b'}
        return go(buttons[key])
    end
    if old.keypressed then return old.keypressed(key, ...) end
end
for _, name in ipairs({'mousepressed','mousemoved','gamepadreleased','joystickreleased','keyreleased',
                        'mousereleased','wheelmoved','touchpressed','touchreleased','touchmoved'}) do
    local original = old[name]
    if original then love[name] = function(...) if not active then return original(...) end end end
end
function love.update(dt)
    feel()
    if task and not task:isRunning() then
        task = nil
        local selected = tab == 'mods' and rowValues()[index]
        reloadMods()
        if selected then
            for row, label in ipairs(rowValues()) do
                if label == selected then index = row; break end
            end
            index = math.min(index, #rowValues())
        end
    end
    if not active and old.update then return old.update(dt) end
end
local function text(s, x, y, size, tint)
    if not font[size] then font[size] = love.graphics.newFont(size) end
    love.graphics.setFont(font[size])
    love.graphics.setColor(unpack(tint or {0.91,0.95,0.99}))
    love.graphics.print(s, x, y)
end
local function fill(x,y,w,h,c,r)
    love.graphics.setColor(unpack(c))
    love.graphics.rectangle('fill',x,y,w,h,r or 0)
end
local function bar(x, y, value, width)
    fill(x,y,width,7,{.16,.18,.23,1},4)
    if value and value > 0 then
        fill(x,y,width*math.min(100,value)/100,7,{.61,.64,.73,1},4)
    end
end
local icons = {}
local function icon(name, x, y)
    local path = '/mnt/mmc/MUOS/theme/sourapple/quick-icons/'..name..'.png'
    if icons[name] == nil then
        local file = io.open(path,'rb')
        if file then
            local data = file:read('*a')
            file:close()
            local ok, img = pcall(function()
                return love.graphics.newImage(love.filesystem.newFileData(data, name..'.png'))
            end)
            icons[name] = ok and img or false
        else
            icons[name] = false
        end
    end
    if icons[name] then
        love.graphics.setColor(1,1,1,1)
        love.graphics.draw(icons[name],x,y,0,.75,.75)
    end
end
local function rule(y)
    fill(20,y,334,1,{.27,.29,.36,1})
end
function love.draw()
    if old.draw then old.draw() end
    if not active then return end
    local g = love.graphics
    g.push('all')
    g.origin()
    g.setCanvas()
    g.setScissor()
    local w,h = g.getDimensions()
    g.scale(w / 640, h / 480)
    fill(0,0,376,480,{.067,.079,.112,1},12)
    for i,name in ipairs({'home','settings','fps'}) do
        local x = 20+(i-1)*53
        if i == tabOrder[tab] then fill(x,12,47,33,{.18,.21,.29,1},7) end
        icon(name,x+11,16)
    end
    rule(54)
    rule(433)
    if love.timer.getTime() >= nextSample then
        local value=tonumber(readPath('/opt/muos/config/settings/general/brightness'))
        local maximum=tonumber(readPath('/opt/muos/device/config/screen/bright'))
        telemetry={volume=tonumber(readPath('/opt/muos/config/settings/general/volume')) or 0,
            brightness=(value and maximum and maximum>0) and math.floor(value*100/maximum) or 0,
            battery=tonumber(readPath('/sys/class/power_supply/axp2202-battery/capacity')) or 0,
            wifi=readPath('/sys/class/net/wlan0/operstate')=='up',
            bluetooth=readPath('/run/muos/bluetooth_state')=='ready',
            power=readPath('/run/waveos-power-cap')~='' and 'On' or 'Off',
            track=readPath('/run/waveos-now-playing')}
        nextSample=love.timer.getTime()+1
    end
    text(os.date('%H:%M'),218,19,17)
    icon('battery',286,16)
    text((telemetry.battery or 0)..'%',316,19,17)
    if tab == 'quick' then
        for i,row in ipairs({
            {'fps',love.timer.getFPS()..' FPS',love.timer.getFPS()*100/60},
            {'wifi',telemetry.wifi and 'Connected' or 'Offline',telemetry.wifi and 100 or 0},
            {'bluetooth',telemetry.bluetooth and 'Ready' or 'Off',telemetry.bluetooth and 100 or 0},
            {'battery',(telemetry.battery or 0)..'%',telemetry.battery},
        }) do
            local y=70+(i-1)*51
            icon(row[1],24,y); text(row[2],60,y+4,17); bar(181,y+11,row[3],171)
        end
        rule(280)
        icon('music',25,310)
        text(telemetry.track ~= '' and telemetry.track or 'No tracks',65,314,17)
        text('Left / Right  Track    A  Play or pause',25,371,15,{.68,.72,.81})
    else
        local title=({settings='Settings',pause='Balatro',mods='Installed mods',catalogue='Mod catalogue'})[tab]
        text(title,22,69,23)
        local entries=rowValues()
        local first=math.max(1,math.min(index-3,#entries-5))
        for row=first,math.min(first+5,#entries) do
            local y=108+(row-first)*43
            if row==index then fill(18,y,338,38,{.18,.21,.29,1},7) end
            text(entries[row],27,y+9,16)
            if tab == 'settings' then
                local item=({volume='volume',brightness='brightness'})[entries[row]:lower()]
                if item then bar(172,y+16,telemetry[item],130); text(telemetry[item]..'%',311,y+9,15)
                elseif row==3 then text(telemetry.power or 'Off',306,y+9,15) end
            elseif tab=='mods' then
                for _,mod in ipairs(localMods) do
                    if mod[1]==entries[row] then
                        text(mod[2],242,y+10,14,mod[2]=='ON' and {.56,.88,.75} or {.69,.73,.81})
                        break
                    end
                end
            end
        end
        if (tab=='mods' or tab=='catalogue') and #notice>0 then
            if not font[14] then font[14]=g.newFont(14) end
            g.setFont(font[14]); g.setColor(.68,.72,.81,1)
            g.printf(notice,23,382,329)
        end
    end
    text('L/R Tabs    A Select    B Back',20,447,15,{.70,.74,.83})
    g.pop()
end
