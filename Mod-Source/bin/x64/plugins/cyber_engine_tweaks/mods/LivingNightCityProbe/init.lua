local MOD_NAME = "Living Night City Probe"
local MAX_CONVERSATION_DISTANCE = 4.0
local DIALOGUE_URL = "https://127.0.0.1:8765/dialogue"
local SPEECH_START_URL = "https://127.0.0.1:8765/speech/start"
local SPEECH_STOP_URL = "https://127.0.0.1:8765/speech/stop"
local SPEECH_CANCEL_URL = "https://127.0.0.1:8765/speech/cancel"
local HOLD_TO_TALK_SECONDS = 0.35
local POLL_INTERVAL_SECONDS = 0.20
local MAX_POLL_ATTEMPTS = 75
local requestInFlight = false
local pollInFlight = false
local activeJobID = nil
local activeTarget = nil
local activeExpectedName = nil
local pollCountdown = 0.0
local pollAttempts = 0
local pendingAudioTarget = nil
local pendingAudioDuration = 3.0
local audioReloadCountdown = 0.0
local talkingTarget = nil
local talkingCountdown = 0.0
local httpListener = nil
local speechListener = nil
local talkKeyDown = false
local talkHoldSeconds = 0.0
local speechContext = nil
local speechTarget = nil
local lastRandomTalkingExpressionIndex = nil
local talkingExpressionIds = {
    231, 232, 233, 234, 235, 236, 237, 238, 239, 240, 241,
    243, 244, 245, 246, 247, 248, 249, 250, 251, 252, 253,
    254, 255, 256, 257, 258, 259, 260, 261, 262, 263, 264,
    265, 266
}

local function chooseRandomTalkingExpression()
    local count = #talkingExpressionIds
    local index = math.random(count)
    if count > 1 and index == lastRandomTalkingExpressionIndex then
        index = (index % count) + 1
    end
    lastRandomTalkingExpressionIndex = index
    return index, talkingExpressionIds[index]
end

local function safeCall(fallback, callback)
    local ok, value = pcall(callback)
    if ok and value ~= nil then
        return value
    end
    return fallback
end

local function distanceBetween(a, b)
    local dx = a.x - b.x
    local dy = a.y - b.y
    local dz = a.z - b.z
    return math.sqrt(dx * dx + dy * dy + dz * dz)
end

local function notify(player, message)
    print("[" .. MOD_NAME .. "] " .. message)
    if player and player.SetWarningMessage then
        player:SetWarningMessage(message)
    end
end

local function playTestVoice(target)
    local ok, played = pcall(function()
        return target:LivingNightCityPlayProbeVoice()
    end)

    if not ok then
        return false, tostring(played)
    end

    if not played then
        return false, "Audioware redscript bridge rejected the selected NPC"
    end

    return true, nil
end

local function stopTalkingAnimation()
    if not talkingTarget then
        return
    end
    local target = talkingTarget
    talkingTarget = nil
    talkingCountdown = 0.0
    pcall(function()
        local stimComp = target:GetStimReactionComponent()
        if stimComp then
            stimComp:DeactiveLookAt(false)
            stimComp:ResetFacial(0)
        end
    end)
end

local function startTalkingAnimation(target, durationSeconds, category, idle)
    stopTalkingAnimation()
    local ok, started = pcall(function()
        local stimComp = target:GetStimReactionComponent()
        local animComp = target:GetAnimationControllerComponent()
        if not stimComp or not animComp then
            return false
        end
        local animFeat = NewObject("handle:AnimFeature_FacialReaction")
        animFeat.category = category or 3
        animFeat.idle = idle or 5
        stimComp:ActivateReactionLookAt(Game.GetPlayer(), false, 1, true, true)
        animComp:ApplyFeature(CName.new("FacialReaction"), animFeat)
        return true
    end)
    if ok and started then
        talkingTarget = target
        talkingCountdown = math.max(0.8, math.min(durationSeconds or 3.0, 12.0))
        print(string.format(
            "[%s] Talking animation started for %.2f seconds.",
            MOD_NAME,
            talkingCountdown
        ))
        return true
    end
    print("[" .. MOD_NAME .. "] Talking animation unavailable: " .. tostring(started))
    return false
end

local function clearRequest()
    requestInFlight = false
    pollInFlight = false
    activeJobID = nil
    activeTarget = nil
    activeExpectedName = nil
    pollCountdown = 0.0
    pollAttempts = 0
end

local function handleCompletedDialogue(payload)
    local player = Game.GetPlayer()
    notify(player, string.format(
        "%s: %s",
        tostring(payload.npc_name or activeExpectedName),
        payload.text
    ))

    print(string.format(
        "[%s] Dialogue mode=%s model=%s latency_ms=%s",
        MOD_NAME,
        tostring(payload.mode),
        tostring(payload.model),
        tostring(payload.latency_ms)
    ))

    if payload.play_audio ~= false then
        local targetForAudio = activeTarget
        local reloadOk, reloaded = pcall(function()
            return targetForAudio:LivingNightCityReloadProbeAudio()
        end)
        if reloadOk and reloaded then
            pendingAudioTarget = targetForAudio
            pendingAudioDuration = safeCall(3.0, function()
                return tonumber(payload.tts.duration_ms) / 1000.0
            end)
            audioReloadCountdown = 0.75
            print("[" .. MOD_NAME .. "] Audioware hot reload requested.")
        else
            print("[" .. MOD_NAME .. "] Audioware hot reload failed: " .. tostring(reloaded))
            notify(player, "Living Night City: Text received; audio reload failed")
        end
    end
    clearRequest()
end

local function decodeResponse(response)
    if not response then
        return nil, 0, "No response"
    end
    local statusCode = safeCall(0, function()
        return response:GetStatusCode()
    end)
    local responseText = safeCall("", function()
        return response:GetText()
    end)
    local decodedOk, payload = pcall(json.decode, responseText)
    if not decodedOk or type(payload) ~= "table" then
        return nil, statusCode, "Invalid JSON: " .. tostring(responseText)
    end
    return payload, statusCode, nil
end

local function handleSubmitResponse(response)
    local player = Game.GetPlayer()
    local payload, statusCode, responseError = decodeResponse(response)
    if not payload or statusCode ~= 202 or type(payload.job_id) ~= "string" then
        print("[" .. MOD_NAME .. "] Submit failed: " .. tostring(responseError))
        notify(player, "Living Night City: Dialogue server rejected request")
        clearRequest()
        return
    end
    activeJobID = payload.job_id
    pollCountdown = POLL_INTERVAL_SECONDS
    print("[" .. MOD_NAME .. "] Dialogue job accepted: " .. activeJobID)
end

local function handlePollResponse(response)
    pollInFlight = false
    local player = Game.GetPlayer()
    local payload, statusCode, responseError = decodeResponse(response)
    if not payload or statusCode ~= 200 then
        print("[" .. MOD_NAME .. "] Poll failed: " .. tostring(responseError))
        notify(player, "Living Night City: Could not retrieve dialogue")
        clearRequest()
        return
    end
    if payload.status == "complete" and type(payload.text) == "string" then
        print("[" .. MOD_NAME .. "] Completed job response: " .. json.encode(payload))
        handleCompletedDialogue(payload)
        return
    end
    if payload.status ~= "pending" and payload.status ~= "processing" then
        notify(player, "Living Night City: Dialogue job failed")
        clearRequest()
        return
    end
    pollCountdown = POLL_INTERVAL_SECONDS
end

local function sendDialogueRequest(player, target, context)
    if requestInFlight then
        notify(player, "Living Night City: Dialogue request already in progress")
        return
    end

    if not AsyncHttpClient or not HttpCallback or not NewProxy then
        notify(player, "Living Night City: RedHttpClient is not installed")
        return
    end

    local encodedOk, requestBody = pcall(json.encode, context)
    if not encodedOk then
        print("[" .. MOD_NAME .. "] JSON encoding failed: " .. tostring(requestBody))
        notify(player, "Living Night City: Could not encode NPC context")
        return
    end

    requestInFlight = true
    activeTarget = target
    activeExpectedName = context.npc_name
    httpListener = NewProxy({
        OnDialogueSubmitted = {
            args = { "handle:HttpResponse" },
            callback = function(response)
                handleSubmitResponse(response)
            end
        },
        OnDialoguePolled = {
            args = { "handle:HttpResponse" },
            callback = function(response)
                handlePollResponse(response)
            end
        }
    })

    local callback = HttpCallback.Create(
        httpListener:Target(),
        httpListener:Function("OnDialogueSubmitted")
    )

    local sendOk, sendError = pcall(function()
        AsyncHttpClient.Post(callback, DIALOGUE_URL, requestBody)
    end)
    if not sendOk then
        clearRequest()
        print("[" .. MOD_NAME .. "] HTTP request failed: " .. tostring(sendError))
        notify(player, "Living Night City: Could not contact dialogue server")
        return
    end
    print("[" .. MOD_NAME .. "] POST " .. DIALOGUE_URL .. " " .. requestBody)
end

local function pollDialogueJob()
    if not requestInFlight or pollInFlight or not activeJobID then
        return
    end
    pollAttempts = pollAttempts + 1
    if pollAttempts > MAX_POLL_ATTEMPTS then
        notify(Game.GetPlayer(), "Living Night City: Dialogue request timed out")
        clearRequest()
        return
    end

    pollInFlight = true
    local callback = HttpCallback.Create(
        httpListener:Target(),
        httpListener:Function("OnDialoguePolled")
    )
    local pollUrl = DIALOGUE_URL .. "/" .. activeJobID
    local pollOk, pollError = pcall(function()
        AsyncHttpClient.Get(callback, pollUrl)
    end)
    if not pollOk then
        print("[" .. MOD_NAME .. "] Poll request failed: " .. tostring(pollError))
        notify(Game.GetPlayer(), "Living Night City: Could not poll dialogue server")
        clearRequest()
    end
end

local function captureLookAtNPC()
    local player = Game.GetPlayer()
    if not player then
        print("[" .. MOD_NAME .. "] Player is not available.")
        return nil, nil, nil
    end

    local targeting = Game.GetTargetingSystem()
    local target = targeting:GetLookAtObject(player, true, false)
        or targeting:GetLookAtObject(player, false, false)

    if not target then
        notify(player, "Living Night City: No target found")
        return nil, nil, nil
    end

    local isNPC = safeCall(false, function() return target:IsNPC() end)
    local isReplacer = safeCall(false, function() return target:IsReplacer() end)
    if not isNPC and not isReplacer then
        notify(player, "Living Night City: Target is not an NPC")
        return nil, nil, nil
    end

    local playerPosition = player:GetWorldPosition()
    local targetPosition = target:GetWorldPosition()
    local distance = distanceBetween(playerPosition, targetPosition)

    if distance > MAX_CONVERSATION_DISTANCE then
        notify(player, string.format(
            "Living Night City: NPC is too far away (%.1f m)",
            distance
        ))
        return nil, nil, nil
    end

    local name = safeCall("Unnamed NPC", function()
        return target:GetTweakDBDisplayName(true)
    end)
    if name == "" then
        name = "Unnamed NPC"
    end

    local entityID = safeCall("Unavailable", function()
        return tostring(target:GetEntityID())
    end)
    local entityHash = safeCall("Unavailable", function()
        return tostring(target:GetEntityID().hash)
    end)
    local recordID = safeCall("Unavailable", function()
        return tostring(target:GetRecordID())
    end)
    local className = safeCall("Unavailable", function()
        return tostring(target:GetClassName())
    end)
    local appearance = safeCall("Unavailable", function()
        return NameToString(target:GetCurrentAppearanceName())
    end)
    local affiliation = safeCall("Unavailable", function()
        return tostring(target:GetAttitudeAgent():GetAttitudeGroup())
    end)

    print("")
    print("========== " .. MOD_NAME .. " ==========")
    print("Name:       " .. tostring(name))
    print("Distance:   " .. string.format("%.2f m", distance))
    print("Entity ID:  " .. entityID)
    print("Entity hash:" .. entityHash)
    print("Record ID:  " .. recordID)
    print("Class:      " .. className)
    print("Appearance: " .. tostring(appearance))
    print("Affiliation:" .. tostring(affiliation))
    print(string.format(
        "Position:   x=%.2f y=%.2f z=%.2f",
        targetPosition.x,
        targetPosition.y,
        targetPosition.z
    ))
    print("==============================================")

    return player, target, {
        npc_name = tostring(name),
        entity_id = entityID,
        entity_hash = entityHash,
        record_id = recordID,
        class_name = className,
        appearance = tostring(appearance),
        affiliation = tostring(affiliation),
        distance = distance,
        position = {
            x = targetPosition.x,
            y = targetPosition.y,
            z = targetPosition.z
        }
    }
end

local function inspectLookAtNPC()
    local player, target, context = captureLookAtNPC()
    if context then
        sendDialogueRequest(player, target, context)
    end
end

local function postSpeechControl(url, body, callbackName)
    local callback = HttpCallback.Create(
        speechListener:Target(),
        speechListener:Function(callbackName)
    )
    local ok, err = pcall(function()
        AsyncHttpClient.Post(callback, url, body or "{}")
    end)
    if not ok then
        print("[" .. MOD_NAME .. "] Speech HTTP failed: " .. tostring(err))
        return false
    end
    return true
end

local function beginPlayerSpeech()
    if requestInFlight or talkKeyDown then
        return
    end
    local player, target, context = captureLookAtNPC()
    if not context then
        return
    end
    speechContext = context
    speechTarget = target
    talkKeyDown = true
    talkHoldSeconds = 0.0
    speechListener = NewProxy({
        OnSpeechStarted = {
            args = { "handle:HttpResponse" },
            callback = function(response)
                local payload, statusCode = decodeResponse(response)
                if not payload or statusCode ~= 200 or payload.ok == false then
                    notify(Game.GetPlayer(), "Living Night City: Microphone could not start")
                else
                    notify(Game.GetPlayer(), "Living Night City: Listening...")
                end
            end
        },
        OnSpeechCancelled = {
            args = { "handle:HttpResponse" },
            callback = function(response) end
        },
        OnSpeechStopped = {
            args = { "handle:HttpResponse" },
            callback = function(response)
                handleSubmitResponse(response)
            end
        },
        OnDialoguePolled = {
            args = { "handle:HttpResponse" },
            callback = function(response)
                handlePollResponse(response)
            end
        }
    })
    postSpeechControl(SPEECH_START_URL, "{}", "OnSpeechStarted")
end

local function endPlayerSpeech()
    if not talkKeyDown then
        return
    end
    talkKeyDown = false
    local player = Game.GetPlayer()
    local context = speechContext
    local target = speechTarget
    speechContext = nil
    speechTarget = nil

    if talkHoldSeconds < HOLD_TO_TALK_SECONDS then
        postSpeechControl(SPEECH_CANCEL_URL, "{}", "OnSpeechCancelled")
        if context and target then
            sendDialogueRequest(player, target, context)
        end
        return
    end

    local encodedOk, body = pcall(json.encode, context)
    if not encodedOk then
        notify(player, "Living Night City: Could not encode conversation context")
        return
    end
    requestInFlight = true
    activeTarget = target
    activeExpectedName = context.npc_name
    httpListener = speechListener
    notify(player, "Living Night City: Transcribing...")
    if not postSpeechControl(SPEECH_STOP_URL, body, "OnSpeechStopped") then
        clearRequest()
    end
end

registerForEvent("onInit", function()
    print("[" .. MOD_NAME .. "] Loaded successfully.")
end)

registerForEvent("onUpdate", function(deltaTime)
    if talkKeyDown then
        talkHoldSeconds = talkHoldSeconds + deltaTime
    end
    if requestInFlight and activeJobID and not pollInFlight then
        pollCountdown = pollCountdown - deltaTime
        if pollCountdown <= 0 then
            pollDialogueJob()
        end
    end
    if pendingAudioTarget then
        audioReloadCountdown = audioReloadCountdown - deltaTime
        if audioReloadCountdown <= 0 then
            local target = pendingAudioTarget
            pendingAudioTarget = nil
            audioReloadCountdown = 0.0
            local played, audioError = playTestVoice(target)
            if not played then
                print("[" .. MOD_NAME .. "] Audio test failed: " .. tostring(audioError))
                notify(Game.GetPlayer(), "Living Night City: Text received; spatial audio failed")
            else
                local expressionNumber, idle = chooseRandomTalkingExpression()
                startTalkingAnimation(target, pendingAudioDuration, 7, idle)
                print(string.format(
                    "[%s] Generated speech using Talking %02d, category 7 idle %d.",
                    MOD_NAME,
                    expressionNumber,
                    idle
                ))
            end
        end
    end
    if talkingTarget then
        talkingCountdown = talkingCountdown - deltaTime
        if talkingCountdown <= 0 then
            stopTalkingAnimation()
        end
    end
end)

registerInput(
    "LivingNightCityInspectNPC",
    "Living Night City: Tap for NPC line / Hold to speak",
    function(down)
        if down then
            beginPlayerSpeech()
        else
            endPlayerSpeech()
        end
    end
)




