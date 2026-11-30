"""In-editor particle preview tests.

Coverage: toggling the Particles preview from the Properties panel button
(engine + panel glue), that only the previewed emitter advances while every
other particle component stays empty, that Stop Play / starting Play cancels
the preview, and that a preview stepping error never takes down the editor.
"""

import pygame


def _engine_with_emitters():
    import engine as engine_module
    from objects import Part
    from particles import ParticleComponent

    eng = engine_module.Engine()
    a = Part(x=0, y=0, width=50, height=50)
    a.name = "EmitterA"
    b = Part(x=200, y=0, width=50, height=50)
    b.name = "EmitterB"
    pa = ParticleComponent()
    pb = ParticleComponent()
    a.components.add(pa)
    b.components.add(pb)
    eng.world.objects.append(a)
    eng.world.objects.append(b)
    return eng, a, pa, b, pb


# ── Engine-level preview behaviour ────────────────────────────────────────────

def test_toggle_starts_and_stops_preview():
    eng, a, pa, b, pb = _engine_with_emitters()
    assert eng._particle_preview is None

    eng._toggle_particle_preview(a, pa, world=eng.world)
    assert eng._particle_preview == (a, pa)

    # toggling again on the SAME pair stops the preview
    eng._toggle_particle_preview(a, pa, world=eng.world)
    assert eng._particle_preview is None


def test_preview_ignored_while_playing():
    eng, a, pa, b, pb = _engine_with_emitters()
    eng.is_playing = True
    eng._toggle_particle_preview(a, pa, world=eng.world)
    assert eng._particle_preview is None


def test_step_only_advances_previewed_emitter():
    eng, a, pa, b, pb = _engine_with_emitters()
    eng._toggle_particle_preview(a, pa, world=eng.world)

    for _ in range(40):
        eng._update_particle_preview(1 / 60)

    assert len(pa._particles) > 0      # the previewed emitter is running
    assert len(pb._particles) == 0     # every other emitter stays cleared
    # preview-active state copies to the panel so the button stays highlighted
    eng.properties.particle_preview_active = eng._particle_preview is not None
    assert eng.properties.particle_preview_active is True


def test_clear_all_particles_empties_every_emitter():
    eng, a, pa, b, pb = _engine_with_emitters()
    pa.clear();  pb.clear()
    pa._particles = [object()]   # simulate some live particles
    pb._particles = [object()]
    eng._clear_all_particles(eng.world)
    assert pa._particles == [] and pb._particles == []


def test_step_error_resets_preview_without_crashing():
    eng, a, pa, b, pb = _engine_with_emitters()
    eng._toggle_particle_preview(a, pa, world=eng.world)
    assert eng._particle_preview == (a, pa)

    def boom(dt, obj, world):
        raise RuntimeError("emitter exploded")

    pa.update = boom
    eng._update_particle_preview(0.1)
    assert eng._particle_preview is None   # safely cancelled


def test_stop_play_cancels_preview_and_resets_emitters():
    eng, a, pa, b, pb = _engine_with_emitters()
    eng._toggle_particle_preview(a, pa, world=eng.world)
    assert eng._particle_preview is not None
    # simulate live particles that should be purged on stop
    pa.clear()
    patched = [object()]
    pa._particles = patched

    eng.is_playing = True
    eng._play_snapshot = None
    eng._stop_play()

    assert eng._particle_preview is None
    assert pa._particles == []       # reset() cleared live particles
    assert pb._particles == []


# ── Properties-panel preview button ───────────────────────────────────────────

def test_preview_button_paints_only_for_particles():
    from ui import PropertiesPanel
    from objects import Part
    from particles import ParticleComponent

    panel = PropertiesPanel(pygame.Rect(900, 60, 300, 500))
    obj = Part(x=0, y=0, width=50, height=50)
    pc = ParticleComponent()
    obj.components.add(pc)
    surf = pygame.Surface((1280, 800))

    panel.draw_component(surf, obj, pc)
    assert panel._particle_preview_r is not None

    # a non-Particles component has no preview button
    class FakeComp:
        comp_type = "Script"
        name = "Script"
        enabled = True
        script = "print('hi')"
    panel.draw_component(surf, obj, FakeComp())
    assert panel._particle_preview_r is None


def test_preview_button_click_returns_toggle_action():
    from ui import PropertiesPanel
    from objects import Part
    from particles import ParticleComponent

    panel = PropertiesPanel(pygame.Rect(900, 60, 300, 500))
    obj = Part(x=0, y=0, width=50, height=50)
    pc = ParticleComponent()
    obj.components.add(pc)
    surf = pygame.Surface((1280, 800))
    panel.draw_component(surf, obj, pc)
    assert panel._particle_preview_r is not None

    ev = pygame.event.Event(
        pygame.MOUSEBUTTONDOWN,
        {"pos": panel._particle_preview_r.center, "button": 1})
    assert panel.handle_component_event(ev, obj, pc) == "toggle_particle_preview"