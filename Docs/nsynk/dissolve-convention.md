# Dissolve convention

NSYNK's word for fading an object in and out is **Dissolve**: **1 = visible, 0 = hidden**. Use it in parameter, variable, function and property names instead of Fade, Opacity or Visibility. This page holds the rules for every Blueprint, material and tool that uses it.

## Default is 1

Everything that has a Dissolve defaults to **1**: Blueprint variables, material parameters, material functions, and any tool or script that creates such assets. Placing an object in a level must give a visible object. Hide it per level or from Sequencer by overriding the value on the placed actor, never through the class default (Miro Hlava, 15 December 2026).

## Blueprint 1, level 0, Sequencer animates

The usual setup, for example for AR content in live shows (Miro Hlava, 18 December 2026):

- **Blueprint:** Dissolve 1 (the default above), so a newly placed actor is visible.
- **Level:** every placed actor overrides Dissolve to **0**, so nothing shows until it is asked for.
- **Level Sequence:** animates Dissolve from 0 to 1 and back.

A sequence then only needs tracks for what it changes; constant keys that repeat the level value are left out.

Exceptions are allowed per project when the content is visible most of the time. In CBRE (Dematic) the systems (`BP_Dematic_<System>`) stay at Dissolve 1 in the level, while the focus lights (`BP_Lights_Focus`, Blueprint default 1) are at 0 in `SL_Lighting`.

## Define a parameter as high up as possible

General rule for every parameter, not only Dissolve (Miro Hlava, 18 December 2026). Put each value at the highest level where it is still correct:

1. **Blueprint class defaults**, when it is the same for every instance of the Blueprint.
2. **The placed actor in the level**, when it differs per actor but stays constant.
3. **A Level Sequence**, only when it changes over time or only for that particular sequence.

Don't repeat a value further down: no level override that equals the class default, no sequence track that only holds the level value. A value that is constant per class is not Instance Editable and not Expose to Cinematics. Example: CBRE's `BuildUpHeight` (the height in cm the build-up effect covers) is set in each `BP_Dematic_<System>` child of `BP_LevelInstanceController`, not on the placed actors and not in Sequencer.

## Standard workflow for a Blueprint

Every exposed Dissolve (and any other exposed look parameter, such as a fade distance) is built the same way. Reference: CBRE's `BP_LevelInstanceController`; also `BP_Warehouse` and `BP_Lights_Controller`.

1. **Variable:** float, default 1, Instance Editable, Expose to Cinematics.
2. **Setter:** a function `Set<Variable>(New<Variable>)`, marked **Call In Editor**. If the parameter has a clear range, it first clamps the incoming value (see below). It sets the variable, then writes it to whatever it drives (CPD on its components, light intensity, ...). The setter is the only place that writes the value. Sequencer calls it automatically because of its name; Call In Editor makes scrubbing a sequence in the editor work without Play.
3. **Construction script:** sets every parameter to itself, `Set<Variable>(<Variable>)`, one call per parameter. That applies Details-panel changes at once and rebuilds the state whenever the construction script runs.
4. **BeginPlay:** the same chain, for Play-in-Editor and Movie Render Queue.

Each setter writes its own parameter; the construction script, not a shared "apply everything" function, is what re-applies all of them. Where two parameters combine into one value (light intensity = `Intensity` × `Dissolve`), both setters may call one small function that writes the combined value. Miro Hlava named this the standard workflow on 15 December 2026.

## Clamp in the setter

General rule for every parameter with a clear range and a setter, not only Dissolve: the setter's first step is a **Clamp** node on the incoming value, limited to the allowed range (0..1 for Dissolve), before the Set node. Everything after it, including the variable itself, then only ever sees valid values, whether they come from Details, Sequencer or another Blueprint (Miro Hlava, 16 December 2026). Parameters without a clear range (light intensity, a fade distance) get no clamp.

Reference: `BP_LevelInstanceController.SetDissolve`, entry at 0, Clamp at 256, Set at 512, call at 768.

## Custom Primitive Data

### Dissolve is stored inverted

A component that nobody has written to reads **0** from CPD, whatever default the material parameter has in other places. So the stored value is **1 − Dissolve**: 0 = visible, 1 = hidden (Miro Hlava, 17 December 2026). New meshes, levels opened on their own and levels edited in place then stay visible.

- **Only the storage is inverted.** The exposed Dissolve, its setter and Sequencer keep 1 = visible.
- **Material:** scalar parameter `Dissolve Inverted`, default 0, Use Custom Primitive Data, followed by a `OneMinus` node. Everything after it works with the normal Dissolve.
- **Setter:** writes `1 - Dissolve`, after the clamp.
- **Saved defaults** of components are 0 for Dissolve.
- Don't invert other values. Ghost and Highlight are off at 0, which is already the right result for a mesh nobody controls.

When an existing project is switched over, look for meshes that use these materials without a controller: they were hidden by accident and appear now. Refresh every material instance that uses the changed function, found by dependency and not by name.

### Write the runtime value and the saved default

When a setter drives a value per component through Custom Primitive Data, it writes **both**:

- `SetCustomPrimitiveDataFloat`: the runtime value. It isn't saved with the level.
- `SetDefaultCustomPrimitiveDataFloat`: the saved default ("Custom Primitive Data Defaults" in the Details panel). Without it, a level reloaded in the editor shows the component with CPD 0 until something reapplies the value. `SetDefaultCustomPrimitiveDataFloat` also resets all runtime values of that component to the saved ones, so re-apply the others afterwards.

At Dissolve 0 the components are also switched off, see the next section.

## At Dissolve 0 everything is switched off

General rule for every Blueprint with a Dissolve (Miro Hlava, 17 December 2026): at Dissolve 0 it switches off everything it controls, so nothing is rendered, casts shadows, affects Lumen or simulates. The controlling Blueprint itself stays enabled, otherwise nothing could switch the content back on.

- **Components:** `SetVisibility(Dissolve > 0)`. Invisible helpers that light the scene (`Affect Indirect Lighting While Hidden`) need that flag switched off too; hiding alone doesn't stop them from blocking light.
- **Actors inside a Level Instance:** hidden in game.
- **Niagara:** deactivated immediately, activated again when Dissolve leaves 0.
- **Restore only what was switched off.** Something that was already hidden before must stay hidden.
- The setter does this last, after the values are written.

Why: a material that is masked out completely still costs time and can still darken its surroundings. Lumen's surface cache ignores opacity masks, and so do MegaLights' ray-traced shadows unless `r.MegaLights.HardwareRayTracing.EvaluateMaterialMode` is 1.

References: `BP_LevelInstanceController.SetDissolve` (calls the C++ function `SetLevelInstanceContentEnabled`), `BP_Warehouse.ApplyDissolve`, `BP_Lights_Controller.ApplyLights`.

## Lights

For light components, Dissolve multiplies the intensity (final intensity = Intensity × Dissolve), and lights at 0 are hidden.
