/*
 * Copyright 2026 Morphe.
 * See the included NOTICE file for GPLv3 Section 7 terms that apply to this code.
 */

package app.morphe.extension.youtube.ambientlight;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

import app.morphe.extension.youtube.ambientlight.AmbientLightController.AmbientPlacement;
import app.morphe.extension.youtube.ambientlight.AmbientFullscreenPolicy.YoutubeAmbientDisable;
import app.morphe.extension.youtube.shared.PlayerType;

/**
 * Tests the fork-only handover between Enhanced Ambient mode and YouTube's own Ambient mode
 * in fullscreen, so only one ambient system is ever active.
 */
public class FullscreenAmbientPolicyTest {
    @Test
    public void youtubeAmbientIsUsedOnlyInSettledFullscreen() {
        for (PlayerType type : PlayerType.values()) {
            assertFalse("Setting off " + type,
                    AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(false, true,
                            YoutubeAmbientDisable.NEVER, type));
            assertFalse("Enhanced off " + type,
                    AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(true, false,
                            YoutubeAmbientDisable.NEVER, type));
            assertFalse("Both off " + type,
                    AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(false, false,
                            YoutubeAmbientDisable.NEVER, type));
            assertTrue("Setting and Enhanced on " + type,
                    AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(true, true,
                            YoutubeAmbientDisable.NEVER, type)
                            == (type == PlayerType.WATCH_WHILE_FULLSCREEN));
        }
    }

    @Test
    public void everyDisableOptionIsRespectedInFullscreen() {
        // NEVER: the handoff can use YouTube's Ambient mode in settled fullscreen.
        assertTrue(AmbientFullscreenPolicy.allowsYoutubeAmbient(YoutubeAmbientDisable.NEVER));
        assertTrue(AmbientFullscreenPolicy.allowsYoutubeAmbientInFullscreen(YoutubeAmbientDisable.NEVER));
        assertFalse(AmbientFullscreenPolicy.usesDefaultFullscreenBackground(
                YoutubeAmbientDisable.NEVER, false));
        // FULLSCREEN: YouTube's Ambient mode stays off in fullscreen, outside fullscreen allowed.
        assertTrue(AmbientFullscreenPolicy.allowsYoutubeAmbient(YoutubeAmbientDisable.FULLSCREEN));
        assertFalse(AmbientFullscreenPolicy.allowsYoutubeAmbientInFullscreen(YoutubeAmbientDisable.FULLSCREEN));
        assertTrue(AmbientFullscreenPolicy.usesDefaultFullscreenBackground(
                YoutubeAmbientDisable.FULLSCREEN, false));
        // ALWAYS: YouTube's Ambient mode is off everywhere.
        assertFalse(AmbientFullscreenPolicy.allowsYoutubeAmbient(YoutubeAmbientDisable.ALWAYS));
        assertFalse(AmbientFullscreenPolicy.allowsYoutubeAmbientInFullscreen(YoutubeAmbientDisable.ALWAYS));
        assertTrue(AmbientFullscreenPolicy.usesDefaultFullscreenBackground(
                YoutubeAmbientDisable.ALWAYS, false));
        for (YoutubeAmbientDisable disable : YoutubeAmbientDisable.values()) {
            final boolean handoffAllowed = disable == YoutubeAmbientDisable.NEVER;
            for (PlayerType type : PlayerType.values()) {
                assertFalse("Handoff only at fullscreen with " + disable + " " + type,
                        AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(true, true, disable, type)
                                && (!handoffAllowed || type != PlayerType.WATCH_WHILE_FULLSCREEN));
                assertFalse("Disabled handoff with " + disable + " " + type,
                        !handoffAllowed
                                && AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(true, true, disable, type));
            }
        }
    }

    @Test
    public void youtubeAmbientFeatureFlagGateRespectsEveryDisableOption() {
        // NEVER: the handoff keeps flags ready even while Enhanced replaces Ambient mode.
        assertTrue(AmbientFullscreenPolicy.allowsYoutubeAmbientFeatureFlag(
                true, true, true, YoutubeAmbientDisable.NEVER));
        assertFalse(AmbientFullscreenPolicy.allowsYoutubeAmbientFeatureFlag(
                true, true, false, YoutubeAmbientDisable.NEVER));
        // FULLSCREEN: the handoff is not used, so flags follow the normal replace rule.
        assertFalse(AmbientFullscreenPolicy.allowsYoutubeAmbientFeatureFlag(
                true, true, true, YoutubeAmbientDisable.FULLSCREEN));
        assertTrue(AmbientFullscreenPolicy.allowsYoutubeAmbientFeatureFlag(
                true, false, true, YoutubeAmbientDisable.FULLSCREEN));
        // ALWAYS: flags are off even with the handoff setting on.
        for (boolean original : new boolean[]{false, true}) {
            for (boolean replaces : new boolean[]{false, true}) {
                assertFalse(AmbientFullscreenPolicy.allowsYoutubeAmbientFeatureFlag(
                        original, replaces, true, YoutubeAmbientDisable.ALWAYS));
                assertFalse(AmbientFullscreenPolicy.allowsYoutubeAmbientFeatureFlag(
                        original, replaces, false, YoutubeAmbientDisable.ALWAYS));
            }
        }
    }

    @Test
    public void transitionsKeepEnhancedAmbientModeUntilFullscreenSettles() {
        // Entering fullscreen still shows Enhanced Ambient mode while the player slides.
        assertFalse(AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(
                true, true, YoutubeAmbientDisable.NEVER,
                PlayerType.WATCH_WHILE_SLIDING_MAXIMIZED_FULLSCREEN));
        // Leaving fullscreen switches back while the player slides out, never in between.
        assertFalse(AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(
                true, true, YoutubeAmbientDisable.NEVER, PlayerType.WATCH_WHILE_MAXIMIZED));
        assertFalse(AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(
                true, true, YoutubeAmbientDisable.NEVER,
                PlayerType.WATCH_WHILE_SLIDING_MINIMIZED_MAXIMIZED));
    }

    @Test
    public void enhancedAndYoutubeAmbientNeverLightFullscreenTogether() {
        for (AmbientPlacement placement : AmbientPlacement.values()) {
            for (PlayerType type : PlayerType.values()) {
                boolean youtubeAmbient = AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(
                        true, true, YoutubeAmbientDisable.NEVER, type);
                boolean enhanced = AmbientLightPolicy.allowsPlacement(placement, type, false)
                        && !youtubeAmbient;
                assertFalse("Both ambient systems at " + placement + " " + type,
                        youtubeAmbient && enhanced);
                if (type == PlayerType.WATCH_WHILE_FULLSCREEN) {
                    assertTrue("YouTube Ambient mode at " + placement,
                            youtubeAmbient && !enhanced);
                }
            }
        }
    }

    @Test
    public void youtubeAmbientStaysOffWithoutEnhancedAmbientMode() {
        // Without Enhanced Ambient mode YouTube's own Ambient mode is controlled by the
        // disable Ambient mode settings, and the fullscreen handover does nothing.
        for (YoutubeAmbientDisable disable : YoutubeAmbientDisable.values()) {
            for (PlayerType type : PlayerType.values()) {
                assertFalse("YouTube Ambient mode without Enhanced " + disable + " " + type,
                        AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(true, false, disable, type));
            }
        }
    }
}
