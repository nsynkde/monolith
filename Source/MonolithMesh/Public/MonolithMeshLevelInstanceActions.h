#pragma once

#include "CoreMinimal.h"
#include "MonolithToolRegistry.h"

/**
 * NSYNK addition (not upstream Monolith): dialog-free Level Instance / Packed Level Actor workflow.
 *
 * mesh.level_instance_list         list Level Instances and Packed Level Actors in the editor world
 * mesh.level_instance_create       create a Level Instance or Packed Level Actor from actors (no Save As dialogs)
 * mesh.level_instance_edit         enter edit mode on one
 * mesh.level_instance_commit       save (or discard) the one being edited; packed actors re-pack on commit
 * mesh.level_instance_add_actors   move world actors into an existing one (edit -> move -> commit)
 * mesh.level_instance_break        break one back into loose actors
 * mesh.level_instance_repack       rebuild a Packed Level Actor Blueprint from its source level
 * mesh.level_instance_set_external_actors  store the instance level's actors in the .umap or as one file per actor
 *
 * Actor sets for create/add_actors come from actor_names, use_selection, or inside_actor (every actor whose
 * bounds sit fully inside another actor's bounds, e.g. a marker cube), filtered by class_filter / level_filter.
 */
class FMonolithMeshLevelInstanceActions
{
public:
	static void RegisterActions(FMonolithToolRegistry& Registry);

private:
	static FMonolithActionResult List(const TSharedPtr<FJsonObject>& Params);
	static FMonolithActionResult Create(const TSharedPtr<FJsonObject>& Params);
	static FMonolithActionResult Edit(const TSharedPtr<FJsonObject>& Params);
	static FMonolithActionResult Commit(const TSharedPtr<FJsonObject>& Params);
	static FMonolithActionResult AddActors(const TSharedPtr<FJsonObject>& Params);
	static FMonolithActionResult Break(const TSharedPtr<FJsonObject>& Params);
	static FMonolithActionResult Repack(const TSharedPtr<FJsonObject>& Params);
	static FMonolithActionResult SetExternalActors(const TSharedPtr<FJsonObject>& Params);
};
