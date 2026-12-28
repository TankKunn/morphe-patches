/*
 * Copyright 2026 Morphe.
 * See the included NOTICE file for GPLv3 Section 7 terms that apply to this code.
 */

package app.morphe.extension.youtube.ambientlight;

import app.morphe.extension.youtube.shared.PlayerType;

/**
 * Pure policy for the fork-only handover between Enhanced Ambient mode and YouTube's own Ambient
 * mode in fullscreen. Kept free of Android classes so JVM unit tests can verify it directly.
 */
final class AmbientFullscreenPolicy {
    /**
     * Where YouTube's own Ambient mode is disabled. These values match upstream dev's
     * DisableAmbientMode setting; stable builds map their two switches onto them.
     */
    enum YoutubeAmbientDisable {
        NEVER,
        FULLSCREEN,
        ALWAYS
    }

    private AmbientFullscreenPolicy() {
    }

    /**
     * @return If YouTube's own Ambient mode may be used at all by the disable setting.
     *         {@code FULLSCREEN} still allows it outside fullscreen; {@code ALWAYS} never does.
     */
    static boolean allowsYoutubeAmbient(YoutubeAmbientDisable disable) {
        return disable != YoutubeAmbientDisable.ALWAYS;
    }

    /**
     * @return If YouTube's own Ambient mode may be used in fullscreen by the handoff.
     */
    static boolean allowsYoutubeAmbientInFullscreen(YoutubeAmbientDisable disable) {
        return disable == YoutubeAmbientDisable.NEVER;
    }

    /**
     * @return If YouTube's fullscreen player should keep its plain default background.
     */
    static boolean usesDefaultFullscreenBackground(YoutubeAmbientDisable disable,
                                                   boolean replacesAmbientMode) {
        return disable != YoutubeAmbientDisable.NEVER || replacesAmbientMode;
    }

    /**
     * Decides if YouTube's own Ambient mode lights the fullscreen player in place of Enhanced
     * Ambient mode. Only settled fullscreen counts: entering and leaving fullscreen keeps
     * Enhanced Ambient mode until the transition is over. A disable setting of {@code FULLSCREEN}
     * or {@code ALWAYS} prevents the handoff, so Enhanced Ambient mode keeps its own placement.
     */
    static boolean usesYoutubeAmbientInFullscreen(boolean settingEnabled, boolean enhancedEnabled,
                                                  YoutubeAmbientDisable disable, PlayerType type) {
        return settingEnabled && enhancedEnabled && allowsYoutubeAmbientInFullscreen(disable)
                && type == PlayerType.WATCH_WHILE_FULLSCREEN;
    }

    /**
     * Gate for YouTube's Ambient mode feature flags and renderer. While "Use YouTube's Ambient
     * mode in fullscreen" is on and the disable setting does not turn fullscreen Ambient mode off,
     * the flags stay enabled whatever the player type, so YouTube's own Ambient mode is ready
     * when the player enters fullscreen. {@code ALWAYS} still disables them everywhere.
     */
    static boolean allowsYoutubeAmbientFeatureFlag(boolean original, boolean replacesAmbientMode,
                                                   boolean fullscreenHandoffSetting,
                                                   YoutubeAmbientDisable disable) {
        if (!allowsYoutubeAmbient(disable)) {
            return false;
        }
        final boolean fullscreenHandoff = fullscreenHandoffSetting
                && allowsYoutubeAmbientInFullscreen(disable);
        return fullscreenHandoff || (!replacesAmbientMode && original);
    }
}
