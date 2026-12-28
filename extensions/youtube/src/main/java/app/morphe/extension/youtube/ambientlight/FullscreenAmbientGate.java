/*
 * Copyright 2026 Morphe.
 * See the included NOTICE file for GPLv3 Section 7 terms that apply to this code.
 */

package app.morphe.extension.youtube.ambientlight;

import android.os.Build;
import android.os.Handler;
import android.os.Looper;

import java.lang.ref.WeakReference;
import java.lang.reflect.Method;
import app.morphe.extension.youtube.ambientlight.AmbientFullscreenPolicy.YoutubeAmbientDisable;
import app.morphe.extension.youtube.settings.Settings;
import app.morphe.extension.youtube.shared.PlayerType;

/**
 * Fork-only handover between Enhanced Ambient mode and YouTube's own Ambient mode in fullscreen.
 * <p>
 * With "Use YouTube's Ambient mode in fullscreen" on, Enhanced Ambient mode stops while the player
 * is settled in fullscreen, so YouTube's own Ambient mode lights the player in place of it. Leaving
 * fullscreen turns Enhanced Ambient mode back on without a restart, so only one ambient system is
 * ever active. Pure decisions live in {@link AmbientFullscreenPolicy}.
 */
public final class FullscreenAmbientGate {
    private static final Handler MAIN_HANDLER = new Handler(Looper.getMainLooper());
    private static final String BRIDGE_START = "patch_ambientStart";
    private static final String BRIDGE_STOP = "patch_ambientStop";
    /** Weak reference to the live YouTube Ambient mode consumer (the fingerprinted qwg instance). */
    private static volatile WeakReference<Object> ambientRendererRef;
    /** Main thread state: if YouTube's Ambient mode renderer subscriptions are running. */
    private static volatile boolean ambientRendererStarted;

    private FullscreenAmbientGate() {
    }

    // FORK_OVERLAY_SETTINGS_BEGIN
    /**
     * Maps this build's "Disable Ambient mode" settings onto the handoff policy. Stable builds
     * have two switches; upstream dev has one setting with NEVER/FULLSCREEN/ALWAYS. The sync
     * overlay rewrites the block between these markers to match the target tree's settings.
     */
    static YoutubeAmbientDisable youtubeAmbientDisable() {
        if (Settings.DISABLE_AMBIENT_MODE.get()) {
            return YoutubeAmbientDisable.ALWAYS;
        }
        if (Settings.DISABLE_FULLSCREEN_AMBIENT_MODE.get()) {
            return YoutubeAmbientDisable.FULLSCREEN;
        }
        return YoutubeAmbientDisable.NEVER;
    }
    // FORK_OVERLAY_SETTINGS_END

    /**
     * @return If Enhanced Ambient mode is on for this app version and its setting. This is a static
     *         property of the settings, unlike {@link #replacesAmbientMode(boolean)}.
     */
    static boolean isEnhancedAmbientEnabled() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && Settings.ENHANCED_AMBIENT_MODE.get();
    }

    /**
     * @return If YouTube's own Ambient mode lights the fullscreen player in place of Enhanced
     *         Ambient mode right now.
     */
    static boolean usesYoutubeAmbientInFullscreen(boolean enhancedEnabled, PlayerType type) {
        return AmbientFullscreenPolicy.usesYoutubeAmbientInFullscreen(
                Settings.ENHANCED_AMBIENT_MODE_USE_YOUTUBE_AMBIENT_IN_FULLSCREEN.get(), enhancedEnabled,
                youtubeAmbientDisable(), type);
    }

    /**
     * Called from {@link app.morphe.extension.youtube.patches.AmbientModePatch#disableAmbientMode}.
     *
     * @return If YouTube's own Ambient mode is allowed by the disable setting at all.
     */
    public static boolean allowsYoutubeAmbient() {
        return AmbientFullscreenPolicy.allowsYoutubeAmbient(youtubeAmbientDisable());
    }

    /**
     * Called from
     * {@link app.morphe.extension.youtube.patches.AmbientModePatch#getFullScreenBackgroundColor}.
     *
     * @return If YouTube's fullscreen player should keep its plain default background.
     */
    public static boolean usesDefaultFullscreenBackground() {
        return AmbientFullscreenPolicy.usesDefaultFullscreenBackground(
                youtubeAmbientDisable(), AmbientLightController.replacesAmbientMode());
    }

    /**
     * Gate for YouTube's Ambient mode feature flags (smali injection).
     *
     * @return If the flags should stay enabled.
     */
    public static boolean isYoutubeAmbientFeatureFlagEnabled(boolean original) {
        return AmbientFullscreenPolicy.allowsYoutubeAmbientFeatureFlag(
                original,
                AmbientLightController.replacesAmbientMode(),
                Settings.ENHANCED_AMBIENT_MODE_USE_YOUTUBE_AMBIENT_IN_FULLSCREEN.get(),
                youtubeAmbientDisable());
    }

    /**
     * Gate for YouTube's Ambient mode renderer (smali injection).
     *
     * @return If the renderer should stay enabled.
     */
    public static boolean isYoutubeAmbientRendererEnabled(boolean original) {
        return isYoutubeAmbientFeatureFlagEnabled(original);
    }

    /**
     * Called from {@link AmbientLightController#replacesAmbientMode()}, from any thread.
     *
     * @return If YouTube's own Ambient mode is replaced by Enhanced Ambient mode right now.
     */
    static boolean replacesAmbientMode(boolean enhancedEnabled) {
        final PlayerType type = PlayerType.getCurrent();
        final boolean replaced = enhancedEnabled && !usesYoutubeAmbientInFullscreen(enhancedEnabled, type);
        return replaced;
    }

    /**
     * @return If YouTube's own Ambient mode may run in fullscreen right now: the fullscreen
     *         handoff toggle and Enhanced Ambient mode are on, and Ambient mode is not disabled.
     */
    public static boolean isYoutubeAmbientFullscreenAllowed() {
        return isEnhancedAmbientEnabled()
                && Settings.ENHANCED_AMBIENT_MODE_USE_YOUTUBE_AMBIENT_IN_FULLSCREEN.get()
                && AmbientFullscreenPolicy.allowsYoutubeAmbientInFullscreen(youtubeAmbientDisable())
                && app.morphe.extension.youtube.patches.AmbientModePatch.isAmbientModeAllowed();
    }

    private static boolean isSettledFullscreen(PlayerType type) {
        return type == PlayerType.WATCH_WHILE_FULLSCREEN;
    }

    /**
     * Called from the player type hook on the main thread. Starts and stops YouTube's own Ambient
     * mode renderer so it only runs while the player is settled in fullscreen.
     */
    public static void onPlayerTypeChanged(PlayerType before, PlayerType after) {
        if (before == after) return;

        final boolean allowed = isYoutubeAmbientFullscreenAllowed();
        final boolean wasFullscreen = isSettledFullscreen(before);
        final boolean isFullscreen = isSettledFullscreen(after);
        if (!allowed) return;

        if (!wasFullscreen && isFullscreen) {
            runOnMainThread(() -> {
                stopAmbientRenderer("enter-fullscreen");
                startAmbientRenderer("enter-fullscreen");
            });
        } else if (wasFullscreen && !isFullscreen) {
            runOnMainThread(() -> stopAmbientRenderer("leave-fullscreen"));
        }
    }

    /**
     * Called when the Ambient mode toggle or the fullscreen handoff setting changes.
     */
    public static void onAmbientModeAllowedChanged(String source) {
        final boolean allowed = isYoutubeAmbientFullscreenAllowed();
        final PlayerType type = PlayerType.getCurrent();
        final boolean fullscreen = isSettledFullscreen(type);
        if (allowed && fullscreen) {
            if (!ambientRendererStarted) {
                runOnMainThread(() -> {
                    stopAmbientRenderer(source);
                    startAmbientRenderer(source);
                });
            }
        } else if (ambientRendererStarted) {
            runOnMainThread(() -> stopAmbientRenderer(source));
        }
    }

    /**
     * Called at the start of YouTube's Ambient mode renderer start. While the fullscreen handoff
     * is on, skips the call outside settled fullscreen and when the renderer is already subscribed.
     *
     * @return If the start call must be skipped.
     */
    public static boolean shouldSkipYoutubeAmbientStart(Object instance) {
        rememberAmbientRenderer(instance);
        final boolean allowed = isYoutubeAmbientFullscreenAllowed();
        final PlayerType type = PlayerType.getCurrent();
        final boolean fullscreen = isSettledFullscreen(type);
        final boolean skip = allowed && (!fullscreen || ambientRendererStarted);
        if (!skip) ambientRendererStarted = true;
        return skip;
    }

    /**
     * Called at the start of YouTube's Ambient mode renderer stop.
     */
    public static void onYoutubeAmbientRendererStop(Object instance) {
        rememberAmbientRenderer(instance);
        ambientRendererStarted = false;
    }

    private static void rememberAmbientRenderer(Object instance) {
        if (instance == null) return;
        final WeakReference<Object> ref = ambientRendererRef;
        final Object current = ref == null ? null : ref.get();
        if (current != instance) {
            ambientRendererRef = new WeakReference<>(instance);
        }
    }

    private static Object ambientRendererInstance() {
        final WeakReference<Object> ref = ambientRendererRef;
        return ref == null ? null : ref.get();
    }

    private static void startAmbientRenderer(String source) {
        if (!isYoutubeAmbientFullscreenAllowed() || !isSettledFullscreen(PlayerType.getCurrent())) {
            return;
        }
        invokeRendererBridge(ambientRendererInstance(), BRIDGE_START, source);
    }

    private static void stopAmbientRenderer(String source) {
        invokeRendererBridge(ambientRendererInstance(), BRIDGE_STOP, source);
    }

    private static void invokeRendererBridge(Object instance, String methodName, String source) {
        if (instance == null) {
            return;
        }
        try {
            final Method method = instance.getClass().getMethod(methodName);
            method.invoke(instance);
        } catch (Throwable ignored) {
            // The original YouTube player lifecycle remains the fallback if reflection fails.
        }
    }

    private static void runOnMainThread(Runnable action) {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            action.run();
        } else {
            MAIN_HANDLER.post(action);
        }
    }

    /**
     * Called from {@link AmbientLightController#update()} on the main thread for every player type
     * change and Ambient mode toggle change.
     *
     * @return If Enhanced Ambient mode should be on for this placement and player type.
     */
    static boolean allowsEnhancedAmbient(boolean enhancedEnabled, boolean placementAllowed, PlayerType type) {
        final boolean ambientToggleAllowed = app.morphe.extension.youtube.patches.AmbientModePatch.isAmbientModeAllowed();
        final boolean youtubeAmbientFullscreen = enhancedEnabled && usesYoutubeAmbientInFullscreen(enhancedEnabled, type);
        final boolean enhanced = placementAllowed && ambientToggleAllowed && !youtubeAmbientFullscreen;
        return enhanced;
    }
}
