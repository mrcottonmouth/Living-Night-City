module LivingNightCityProbe

import Audioware.DynamicEmitterEvent
import Audioware.EmitterSettings
import Audioware.LivingNightCityHotReload

@addMethod(ScriptedPuppet)
public func LivingNightCityReloadProbeAudio() -> Bool {
    LivingNightCityHotReload();
    return true;
}

@addMethod(ScriptedPuppet)
public func LivingNightCityPlayProbeVoice() -> Bool {
    let audioSystem = GameInstance.GetAudioSystemExt(this.GetGame());
    let entityID = this.GetEntityID();
    let emitterTag = n"living_night_city_probe_npc";

    if !audioSystem.IsRegisteredEmitter(entityID, emitterTag)
    && !audioSystem.RegisterEmitter(entityID, emitterTag) {
        return false;
    }

    this.QueueEvent(DynamicEmitterEvent.Create(
        n"living_night_city_probe_greeting_v001",
        emitterTag
    ));
    return true;
}
