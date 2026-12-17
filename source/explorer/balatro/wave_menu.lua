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
local quitFocus
local choices = {'Resume', 'Balatro options', 'Mods', 'Quit game'}
local musicFocus = 2
local transport = {'previous', 'music', 'next'}
local quick = {'Volume', 'Brightness', 'Low power', 'Music', 'Wi-Fi', 'Bluetooth'}
local picker, pickerIndex, pickerWorker
local tabOrder = {quick = 1, pause = 2, mods = 2, catalogue = 2, vpn = 3}
local tabs = {'quick', 'pause', 'vpn'}
local vpnWorker
local networkTask
local telemetry, nextSample = {}, 0
local feelInstalled = false
local function readPath(path)
    local file = io.open(path, 'r')
    if not file then return '' end
    local data = file:read('*l') or ''
    file:close()
    return data
end
local function readMusic()
    local file = io.open('/run/waveos-now-playing', 'r')
    if not file then return '', 0, 0, false end
    local title = file:read('*l') or ''
    local elapsed, duration, playing = (file:read('*l') or ''):match('^(%d+) (%d+) ([01])$')
    file:close()
    return title, tonumber(elapsed) or 0, tonumber(duration) or 0, playing == '1'
end
local function trackTime(seconds)
    return string.format('%d:%02d', math.floor(seconds / 60), seconds % 60)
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
    if row == 4 and direction ~= 'a' then
        musicFocus = math.max(1, math.min(3, musicFocus + (direction == 'left' and -1 or 1)))
        return
    end
    local commands = {
        {left='volume-down', right='volume-up'},
        {left='brightness-down', right='brightness-up'},
        {a='power'},
        {a=transport[musicFocus]},
    }
    local command=commands[row][direction]
    if command then
        local code='os.execute((...))'
        local file=love.filesystem.newFileData(code, 'wave-control.lua')
        local worker=love.thread.newThread(file)
        worker:start('env -u LD_PRELOAD -u LD_LIBRARY_PATH /bin/sh /mnt/mmc/MUOS/theme/sourapple/explorer/wave-controls.sh '..command)
        _G.waveos_control_worker=worker
    end
end
local catalogue = {'Steamodded', 'Amulet', 'Cryptid', 'HandyBalatro', 'Talisman'}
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
local function pickerRows()
    local entries = {}
    local file = io.open('/run/sourapple-quick/'..picker..'.tsv','r')
    if file then
        for line in file:lines() do
            local key, title, status = line:match('^([^\t]+)\t([^\t]+)\t([^\t]+)$')
            if key and key ~= 'settings' then entries[#entries+1] = {key,title,status} end
        end
        file:close()
    end
    return entries
end
local function pickerRun(action, key)
    if pickerWorker and pickerWorker:isRunning() then return end
    local code='os.execute((...))'
    pickerWorker=love.thread.newThread(love.filesystem.newFileData(code,'sourapple-picker.lua'))
    local command='env -u LD_PRELOAD -u LD_LIBRARY_PATH python3 /mnt/mmc/MUOS/theme/sourapple/explorer/connectivity.py '
    local arguments = key and (' '..quoted(key)) or ''
    if picker == 'volume' then
        local group = readPath('/proc/self/stat'):match('^%d+ %b() %S %d+ (%d+)') or '0'
        arguments = ' '..quoted(key or '')..' '..group
    end
    pickerWorker:start(command..action..' '..picker..arguments)
end
local function run(command, name)
    if task and task:isRunning() then return end
    local line = 'python3 '..quoted(helper)..' '..quoted(command)..(name and (' '..quoted(name)) or '')
    task = love.thread.newThread(love.filesystem.newFileData('local command = ...; os.execute(command)', 'wave-task.lua'))
    task:start(line)
    notice = 'Working…'
end
local function vpnRun(action)
    if vpnWorker and vpnWorker:isRunning() then return end
    vpnWorker=love.thread.newThread(love.filesystem.newFileData('os.execute((...))','sourapple-vpn.lua'))
    vpnWorker:start('env -u LD_PRELOAD -u LD_LIBRARY_PATH python3 /mnt/mmc/MUOS/theme/sourapple/explorer/clamidia_client.py quick-'..action)
end
local function vpnValues()
    local file = io.open('/run/sourapple-clamidia/quick.txt','r')
    if not file then return 'Checking…', 'Connect', '' end
    local state, action, detail = file:read('*l','*l','*l')
    file:close()
    return state or 'Checking…', action or 'Connect', detail or ''
end
local function rowValues()
    if tab == 'quick' then return quick end
    if tab == 'pause' then return choices end
    if tab == 'catalogue' then return catalogue end
    if tab == 'vpn' then return {'Connection', 'Check connection'} end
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
    if quitFocus then
        if button == 'dpup' or button == 'dpleft' then quitFocus = 1
        elseif button == 'dpdown' or button == 'dpright' then quitFocus = 2
        elseif button == 'b' then quitFocus = nil
        elseif button == 'a' then
            if quitFocus == 2 then love.event.quit() else quitFocus = nil end
        end
        return
    end
    if picker then
        local rows = pickerRows()
        if button == 'b' then picker = nil
        elseif #rows > 0 then
            pickerIndex = math.min(pickerIndex, #rows)
            if button == 'dpup' then pickerIndex = (pickerIndex - 2) % #rows + 1
            elseif button == 'dpdown' then pickerIndex = pickerIndex % #rows + 1
            elseif picker == 'volume' then
                if button == 'dpleft' or button == 'dpright' then
                    pickerRun(button == 'dpleft' and 'left' or 'right', rows[pickerIndex][1])
                end
            elseif button == 'a' then pickerRun('select', rows[pickerIndex][1]) end
        end
        return
    end
    local list = rowValues()
    if button == 'leftshoulder' or button == 'rightshoulder' then
        local delta = button == 'leftshoulder' and -1 or 1
        tab, index = tabs[(tabOrder[tab] + delta - 1) % #tabs + 1], 1
        if tab == 'vpn' then vpnRun('status') end
    elseif (tab == 'quick') and (button == 'dpleft' or button == 'dpright') then
        if index <= 4 then quickAction(button == 'dpleft' and 'left' or 'right', index) end
    elseif button == 'dpup' then index = (index - 2) % #list + 1
    elseif button == 'dpdown' then index = index % #list + 1
    elseif button == 'b' then goBack()
    elseif button == 'a' then
        if tab == 'quick' then
            if index == 1 then
                picker, pickerIndex = 'volume', 1
                pickerRun('list')
            elseif index > 4 then
                picker, pickerIndex = index == 5 and 'wifi' or 'bluetooth', 1
                pickerRun('list')
            else quickAction('a', index) end
        elseif tab == 'pause' then
            if index == 1 then active = false
            elseif index == 2 then
                active = false
                if old.keypressed then old.keypressed('escape', 'escape', false) end
            elseif index == 3 then
                tab, index = 'mods', 1
                run('list')
            elseif index == 4 then quitFocus = 1 end
        elseif tab == 'vpn' then
            vpnRun(index == 1 and 'toggle' or 'check')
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
        active, tab, index, picker = not active, 'quick', 1, nil
        quitFocus = nil
        if active and (not networkTask or not networkTask:isRunning()) then
            networkTask=love.thread.newThread(love.filesystem.newFileData(
                "os.execute('env -u LD_PRELOAD -u LD_LIBRARY_PATH /bin/sh /mnt/mmc/MUOS/theme/sourapple/explorer/quick-status.sh')", 'wave-network.lua'))
            networkTask:start()
        end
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
    if firstTap >= 0 and love.timer.getTime() - firstTap > .58 then
        firstTap = -10
        love.event.quit()
        return
    end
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
    for i,name in ipairs({'settings','fps','vpn'}) do
        local x = 20+(i-1)*53
        if i == tabOrder[tab] then fill(x,12,47,33,{.18,.21,.29,1},7) end
        icon(name,x+11,16)
    end
    rule(54)
    rule(433)
    if love.timer.getTime() >= nextSample then
        local value=tonumber(readPath('/opt/muos/config/settings/general/brightness'))
        local maximum=tonumber(readPath('/opt/muos/device/config/screen/bright'))
        local track, elapsed, duration, playing = readMusic()
        telemetry={volume=tonumber(readPath('/opt/muos/config/settings/general/volume')) or 0,
            brightness=(value and maximum and maximum>0) and math.floor(value*100/maximum) or 0,
            battery=tonumber(readPath('/sys/class/power_supply/axp2202-battery/capacity')) or 0,
            wifi=readPath('/run/sourapple-quick/wifi'),
            bluetooth=readPath('/run/sourapple-quick/bluetooth'),
            power=readPath('/run/waveos-power-cap')~='' and 'On' or 'Off',
            track=track, elapsed=elapsed, duration=duration, playing=playing}
        nextSample=love.timer.getTime()+1
    end
    text(os.date('%H:%M'),218,19,17)
    icon('battery',286,16)
    text((telemetry.battery or 0)..'%',316,19,17)
    if tab == 'quick' then
        for i,row in ipairs({
            {'wifi',telemetry.wifi ~= '' and telemetry.wifi or 'Offline'},
            {'bluetooth',telemetry.bluetooth ~= '' and telemetry.bluetooth or 'Bluetooth'},
        }) do
            local y=62+(i-1)*39
            if index == i + 4 then fill(18,y,340,33,{.18,.21,.29,1},7) end
            icon(row[1],26,y+5)
            g.setScissor(57*w/640,y*h/480,269*w/640,33*h/480)
            text(row[2],57,y+7,16)
            g.setScissor()
            text('›',337,y+4,18)
        end
        icon('fps',26,157)
        text(love.timer.getFPS()..' FPS',57,160,16)
        rule(208)
        for i,row in ipairs({{'volume',telemetry.volume}, {'brightness',telemetry.brightness}, {'power',nil}}) do
            local y=216+(i-1)*39
            if index == i then fill(18,y,340,34,{.18,.21,.29,1},7) end
            icon(row[1],26,y+5)
            text(quick[i],57,y+8,16)
            local value=telemetry.power or 'Off'
            if row[2] then
                bar(182,y+13,row[2],102)
                value=row[2]..'%'
            end
            if not font[15] then font[15]=g.newFont(15) end
            text(value,345-font[15]:getWidth(value),y+8,15)
        end
        rule(336)
        if index == 4 then fill(18,344,340,81,{.18,.21,.29,1},8) end
        fill(24,350,34,34,{.21,.23,.31,1},7)
        icon('music',29,355)
        local track = telemetry.track ~= '' and telemetry.track or 'No tracks'
        g.setScissor(66*w/640,350*h/480,151*w/640,31*h/480)
        text(track,66,355,16)
        g.setScissor()
        if index == 4 then fill(224+(musicFocus-1)*41,349,32,32,{.40,.44,.56,1},7) end
        icon('previous',228,353)
        icon(telemetry.playing and 'pause' or 'play',269,353)
        icon('next',310,353)
        local elapsed, duration = telemetry.elapsed or 0, telemetry.duration or 0
        bar(66,392,duration > 0 and elapsed * 100 / duration or 0,276)
        text(trackTime(elapsed),66,403,13)
        local finish=trackTime(duration)
        text(finish,342-font[13]:getWidth(finish),403,13)
    elseif quitFocus then
        fill(18,89,340,226,{.10,.12,.17,1},10)
        icon('exit',32,105)
        text('Quit game?',68,104,21)
        text('Unsaved progress will be lost.',32,143,16,{.69,.73,.81})
        for choice, label in ipairs({'Cancel', 'Quit game'}) do
            local y=190+(choice-1)*54
            fill(31,y,314,42,choice==quitFocus and {.18,.21,.30,1} or {.06,.07,.11,1},7)
            text(label,46,y+10,17)
            if choice==quitFocus then text('A',314,y+10,16) end
        end
    elseif tab == 'vpn' then
        local state, action, detail = vpnValues()
        text('Clamidia VPN',22,69,24)
        text(state,22,109,17,{.61,.66,.76,1})
        for row,label in ipairs({action,'Check connection'}) do
            local y = 153 + (row-1)*53
            fill(18,y,340,44,row==index and {.18,.23,.33,1} or {.12,.15,.22,1},8)
            text(label,34,y+10,17)
            if row==index then text('A',326,y+10,16) end
        end
        g.setColor(.61,.66,.76,1)
        if not font[15] then font[15] = g.newFont(15) end
        g.setFont(font[15])
        g.printf(detail,22,273,329)
    else
        local title=({pause='Balatro',mods='Installed mods',catalogue='Mod catalogue'})[tab]
        text(title,22,67,21)
        local entries=rowValues()
        local first=math.max(1,math.min(index-3,#entries-5))
        for row=first,math.min(first+5,#entries) do
            local y=tab=='pause' and 106+(row-first)*53 or 108+(row-first)*43
            if tab=='pause' then
                if row==index then
                    fill(18,y,340,46,{.44,.49,.64,1},8)
                    fill(19,y+1,338,44,{.18,.21,.30,1},7)
                else
                    fill(18,y,340,46,{.10,.12,.17,1},8)
                end
                fill(26,y+7,32,32,row==index and {.25,.30,.42,1} or {.18,.21,.27,1},6)
                icon(({'play','settings','mods','exit'})[row],30,y+11)
                text(entries[row],69,y+14,16)
                if row==index then
                    fill(321,y+12,23,22,{.27,.33,.44,1},8)
                    text('A',327,y+15,14)
                end
            else
                if row==index then fill(18,y,338,38,{.18,.21,.29,1},7) end
                text(entries[row],27,y+9,16)
            end
            if tab=='mods' then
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
    if picker then
        fill(16,65,340,358,{.10,.12,.17,1},12)
        icon(picker,30,75)
        text(picker == 'volume' and 'Volume mixer' or picker == 'wifi' and 'Wi-Fi networks' or 'Bluetooth devices',63,76,17)
        local rows = pickerRows()
        if #rows == 0 then
            local busy = pickerWorker and pickerWorker:isRunning()
            text(picker == 'volume' and 'Loading levels…' or busy and 'Checking…' or
                 picker == 'wifi' and 'No saved Wi-Fi networks' or 'No paired devices',
                 38,122,16)
        end
        local first = math.max(1,math.min(pickerIndex-4,#rows-5))
        for row=first,math.min(first+5,#rows) do
            local y=112+(row-first)*49
            if row==pickerIndex then fill(26,y,320,46,{.18,.21,.29,1},7) end
            g.setScissor(36*w/640,y*h/480,296*w/640,48*h/480)
            text(rows[row][2],36,y+2,16)
            local level = picker == 'volume' and rows[row][3]:match('^(%d+)%%$')
            if level then
                bar(36,y+29,tonumber(level),228)
                text(rows[row][3],280,y+12,14,{.56,.61,.72,1})
            else
                text(rows[row][3],36,y+23,14,{.56,.61,.72,1})
            end
            g.setScissor()
        end
    end
    local hint = tab == 'quick' and index == 4 and 'Left / Right Choose    A Select    B Back'
        or 'L/R Tabs    A Select    B Back'
    if tab == 'quick' and index == 1 then hint='Left / Right Adjust    A Mixer    B Back' end
    if picker then hint=picker=='volume' and 'Left / Right Adjust    B Back' or 'D-pad Navigate    A Select    B Back' end
    if quitFocus then hint='D-pad Choose    A Select    B Cancel' end
    text(hint,20,447,14,{.70,.74,.83})
    g.pop()
end
