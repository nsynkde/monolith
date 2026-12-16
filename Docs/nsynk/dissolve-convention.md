# Dissolve convention

NSYNK's word for fading an object in and out is **Dissolve**: **1 = visible, 0 = hidden**. Use it in parameter, variable, function and property names instead of Fade, Opacity or Visibility. This page holds the rules for every Blueprint, material and tool that uses it.

## Default is 1

Everything that has a Dissolve defaults to **1**: Blueprint variables, material parameters, material functions, the default value a material reads from Custom Primitive Data, and any tool or script that creates such assets. Placing an object in a level must give a visible object. Hide it per level or from Sequencer by overriding the value on the placed actor, never through the class default (Miro Hlava, 15 December 2026).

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

When a setter drives a value per component through Custom Primitive Data (CPD), it writes **both**:

- `SetCustomPrimitiveDataFloat`: the runtime value. It isn't saved with the level.
- `SetDefaultCustomPrimitiveDataFloat`: the saved default ("Custom Primitive Data Defaults" in the Details panel). Without it, a level reloaded in the editor can show the component with CPD 0, that is invisible, until something reapplies the value. This happened on CBRE's `BP_Warehouse` after an editor restart (15 December 2026).

Also hide components at Dissolve 0 (`SetVisibility`): Lumen's surface cache and shadows ignore a masked-out material.

## Lights

For light components, Dissolve multiplies the intensity (final intensity = Intensity × Dissolve), and lights at 0 are hidden.
