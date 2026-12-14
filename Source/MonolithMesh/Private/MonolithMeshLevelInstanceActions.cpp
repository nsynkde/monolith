// NSYNK addition (not upstream Monolith). See MonolithMeshLevelInstanceActions.h.

#include "MonolithMeshLevelInstanceActions.h"
#include "MonolithMeshUtils.h"
#include "MonolithToolRegistry.h"
#include "MonolithParamSchema.h"

#include "Editor.h"
#include "EditorLevelUtils.h"
#include "EngineUtils.h"
#include "Engine/Blueprint.h"
#include "Engine/Brush.h"
#include "Components/BillboardComponent.h"
#include "Engine/Level.h"
#include "Engine/LevelBounds.h"
#include "Engine/Selection.h"
#include "Engine/World.h"
#include "GameFramework/WorldSettings.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Engine/StaticMesh.h"
#include "LevelInstance/LevelInstanceActor.h"
#include "LevelInstance/LevelInstanceInterface.h"
#include "LevelInstance/LevelInstanceSubsystem.h"
#include "LevelInstance/LevelInstanceTypes.h"
#include "PackedLevelActor/PackedLevelActor.h"
#include "PackedLevelActor/PackedLevelActorBuilder.h"
#include "Misc/PackageName.h"
#include "Subsystems/EditorActorSubsystem.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "AssetToolsModule.h"
#include "IAssetTools.h"
#include "Factories/WorldFactory.h"
#include "FileHelpers.h"

namespace MonolithLI
{
	static TArray<TSharedPtr<FJsonValue>> Vec(const FVector& V)
	{
		return { MakeShared<FJsonValueNumber>(V.X), MakeShared<FJsonValueNumber>(V.Y), MakeShared<FJsonValueNumber>(V.Z) };
	}

	static FString LevelName(const AActor* A)
	{
		return A && A->GetLevel() ? A->GetLevel()->GetOutermost()->GetName() : FString();
	}

	static ULevelInstanceSubsystem* Subsystem(UWorld* World)
	{
		return World ? World->GetSubsystem<ULevelInstanceSubsystem>() : nullptr;
	}

	/** Find a Level Instance / Packed Level Actor by label or name. */
	static ILevelInstanceInterface* FindLI(UWorld* World, const FString& Name, AActor*& OutActor, FString& OutError)
	{
		TArray<AActor*> Matches;
		for (TActorIterator<AActor> It(World); It; ++It)
		{
			if (Cast<ILevelInstanceInterface>(*It) && ((*It)->GetActorLabel() == Name || (*It)->GetName() == Name))
			{
				Matches.Add(*It);
			}
		}
		if (Matches.Num() == 0)
		{
			OutError = FString::Printf(TEXT("No Level Instance or Packed Level Actor named '%s'"), *Name);
			return nullptr;
		}
		if (Matches.Num() > 1)
		{
			OutError = FString::Printf(TEXT("'%s' matches %d Level Instances; use the actor name (level_instance_list shows it)"), *Name, Matches.Num());
			return nullptr;
		}
		OutActor = Matches[0];
		return Cast<ILevelInstanceInterface>(OutActor);
	}

	static ULevel* FindLevel(UWorld* World, const FString& Filter)
	{
		ULevel* Best = nullptr;
		for (ULevel* L : World->GetLevels())
		{
			if (!L) continue;
			const FString Pkg = L->GetOutermost()->GetName();
			if (Pkg.Equals(Filter, ESearchCase::IgnoreCase) || FPackageName::GetShortName(Pkg).Equals(Filter, ESearchCase::IgnoreCase))
			{
				return L;
			}
			if (!Best && Pkg.Contains(Filter, ESearchCase::IgnoreCase))
			{
				Best = L;
			}
		}
		return Best;
	}

	static bool IsSkippable(const AActor* A)
	{
		return !A || A->IsA<AWorldSettings>() || A->IsA<ABrush>() || A->IsA<ALevelBounds>() || A->IsTemplate()
			|| !A->GetLevel() || A->IsEditorOnly();
	}

	/**
	 * Bounds of the actor's visible geometry. Skips editor-only components such as Blueprint billboards, which
	 * sit at the actor origin and would otherwise stretch the bounds far outside the real asset.
	 */
	static FBox GeometryBox(const AActor* A)
	{
		FBox Out(ForceInit);
		A->ForEachComponent<UPrimitiveComponent>(true, [&Out](const UPrimitiveComponent* C)
		{
			if (!C->IsRegistered() || C->IsEditorOnly() || C->IsA<UBillboardComponent>() || !C->IsVisible()) return;
			if (C->Bounds.BoxExtent.IsNearlyZero()) return;
			Out += C->Bounds.GetBox();
		});
		if (!Out.IsValid) Out = FBox(A->GetActorLocation(), A->GetActorLocation());
		return Out;
	}

	static bool FullyInside(const AActor* A, const FBox& Box)
	{
		const FBox B = GeometryBox(A);
		return B.Min.X >= Box.Min.X - 1 && B.Min.Y >= Box.Min.Y - 1 && B.Min.Z >= Box.Min.Z - 1
			&& B.Max.X <= Box.Max.X + 1 && B.Max.Y <= Box.Max.Y + 1 && B.Max.Z <= Box.Max.Z + 1;
	}

	/**
	 * Collect actors from actor_names | use_selection | inside_actor, then apply class_filter / level_filter /
	 * exclude_names. Attached children of collected actors are added; attached actors whose parent is not
	 * collected are skipped (they would be torn off their parent).
	 */
	static bool CollectActors(UWorld* World, const TSharedPtr<FJsonObject>& Params, TArray<AActor*>& Out, FString& OutError)
	{
		TArray<AActor*> Candidates;
		const TArray<TSharedPtr<FJsonValue>>* Names = nullptr;
		bool bSelection = false;
		FString InsideName;
		Params->TryGetBoolField(TEXT("use_selection"), bSelection);
		Params->TryGetStringField(TEXT("inside_actor"), InsideName);
		const bool bNames = Params->TryGetArrayField(TEXT("actor_names"), Names) && Names && Names->Num() > 0;

		if (int32(bNames) + int32(bSelection) + int32(!InsideName.IsEmpty()) != 1)
		{
			OutError = TEXT("Give exactly one of: actor_names, use_selection=true, inside_actor");
			return false;
		}

		FString NameLevelFilter;
		Params->TryGetStringField(TEXT("level_filter"), NameLevelFilter);

		AActor* Inside = nullptr;
		if (bNames)
		{
			// Object names (StaticMeshActor_12) repeat across levels, so resolve within level_filter and refuse
			// anything that still matches more than one actor instead of taking the first hit.
			for (const TSharedPtr<FJsonValue>& V : *Names)
			{
				const FString Want = V->AsString();
				TArray<AActor*> Hits;
				for (TActorIterator<AActor> It(World); It; ++It)
				{
					AActor* A = *It;
					if (!A->GetActorLabel().Equals(Want) && !A->GetName().Equals(Want)) continue;
					if (!NameLevelFilter.IsEmpty() && !LevelName(A).Contains(NameLevelFilter, ESearchCase::IgnoreCase)) continue;
					Hits.Add(A);
				}
				if (Hits.Num() == 0)
				{
					OutError = FString::Printf(TEXT("No actor named '%s'%s"), *Want,
						NameLevelFilter.IsEmpty() ? TEXT("") : *FString::Printf(TEXT(" in a level matching '%s'"), *NameLevelFilter));
					return false;
				}
				if (Hits.Num() > 1)
				{
					OutError = FString::Printf(TEXT("'%s' matches %d actors; pass level_filter or a unique label:"), *Want, Hits.Num());
					for (AActor* H : Hits) OutError += FString::Printf(TEXT("\n  - %s (%s) in %s"), *H->GetActorLabel(), *H->GetName(), *LevelName(H));
					return false;
				}
				Candidates.Add(Hits[0]);
			}
		}
		else if (bSelection)
		{
			for (FSelectionIterator It(GEditor->GetSelectedActorIterator()); It; ++It)
			{
				if (AActor* A = Cast<AActor>(*It)) Candidates.Add(A);
			}
		}
		else
		{
			FString Err;
			Inside = MonolithMeshUtils::FindActorByName(InsideName, Err);
			if (!Inside) { OutError = Err; return false; }
			FVector O, E;
			Inside->GetActorBounds(false, O, E);
			const FBox Box(O - E, O + E);
			for (TActorIterator<AActor> It(World); It; ++It)
			{
				if (*It != Inside && !IsSkippable(*It) && FullyInside(*It, Box)) Candidates.Add(*It);
			}
		}

		FString ClassFilter, LevelFilter;
		Params->TryGetStringField(TEXT("class_filter"), ClassFilter);
		Params->TryGetStringField(TEXT("level_filter"), LevelFilter);
		TSet<FString> Exclude;
		const TArray<TSharedPtr<FJsonValue>>* Ex = nullptr;
		if (Params->TryGetArrayField(TEXT("exclude_names"), Ex) && Ex)
		{
			for (const TSharedPtr<FJsonValue>& V : *Ex) Exclude.Add(V->AsString());
		}
		TArray<FString> Classes;
		ClassFilter.ParseIntoArray(Classes, TEXT(","), true);

		TSet<AActor*> Picked;
		for (AActor* A : Candidates)
		{
			if (IsSkippable(A) || Exclude.Contains(A->GetActorLabel()) || Exclude.Contains(A->GetName())) continue;
			if (!LevelFilter.IsEmpty() && !LevelName(A).Contains(LevelFilter, ESearchCase::IgnoreCase)) continue;
			if (Classes.Num() > 0)
			{
				const FString C = A->GetClass()->GetName();
				bool bHit = false;
				for (const FString& F : Classes) bHit |= C.Equals(F.TrimStartAndEnd(), ESearchCase::IgnoreCase);
				if (!bHit) continue;
			}
			Picked.Add(A);
		}

		// Drop attached actors whose parent isn't picked; add children of picked roots.
		for (AActor* A : Picked.Array())
		{
			if (AActor* P = A->GetAttachParentActor(); P && !Picked.Contains(P)) Picked.Remove(A);
		}
		TArray<AActor*> Roots = Picked.Array();
		for (AActor* R : Roots)
		{
			TArray<AActor*> Kids;
			R->GetAttachedActors(Kids, true, true);
			for (AActor* K : Kids) Picked.Add(K);
		}

		Out = Picked.Array();
		Out.Sort([](const AActor& L, const AActor& R) { return L.GetActorLabel() < R.GetActorLabel(); });
		if (Out.Num() == 0)
		{
			OutError = TEXT("No actors matched");
			return false;
		}
		return true;
	}

	static TSharedPtr<FJsonObject> Describe(ULevelInstanceSubsystem* LIS, AActor* A)
	{
		ILevelInstanceInterface* LI = Cast<ILevelInstanceInterface>(A);
		auto O = MakeShared<FJsonObject>();
		O->SetStringField(TEXT("label"), A->GetActorLabel());
		O->SetStringField(TEXT("name"), A->GetName());
		O->SetStringField(TEXT("class"), A->GetClass()->GetPathName());
		O->SetStringField(TEXT("level"), LevelName(A));
		O->SetStringField(TEXT("world_asset"), LI->GetWorldAsset().ToSoftObjectPath().GetLongPackageName());
		O->SetBoolField(TEXT("packed"), A->IsA<APackedLevelActor>());
		O->SetBoolField(TEXT("editing"), LIS && LIS->IsEditingLevelInstance(LI));
		O->SetArrayField(TEXT("location"), Vec(A->GetActorLocation()));
		O->SetArrayField(TEXT("rotation"), Vec(FVector(A->GetActorRotation().Pitch, A->GetActorRotation().Yaw, A->GetActorRotation().Roll)));
		O->SetBoolField(TEXT("hidden_in_game"), A->IsHidden());
		if (A->IsA<APackedLevelActor>())
		{
			TArray<UInstancedStaticMeshComponent*> ISMs;
			A->GetComponents(ISMs);
			int32 Total = 0;
			TMap<FString, int32> Counts;
			for (UInstancedStaticMeshComponent* C : ISMs)
			{
				Counts.FindOrAdd(C->GetStaticMesh() ? C->GetStaticMesh()->GetName() : TEXT("<none>")) += C->GetInstanceCount();
				Total += C->GetInstanceCount();
			}
			auto Meshes = MakeShared<FJsonObject>();
			for (const auto& P : Counts) Meshes->SetNumberField(P.Key, P.Value);
			O->SetNumberField(TEXT("instances"), Total);
			O->SetObjectField(TEXT("meshes"), Meshes);
		}
		return O;
	}

	/** Packed Level Actors get replaced when their Blueprint recompiles on commit; look the actor up again by label. */
	static AActor* Refresh(UWorld* World, AActor* Stale, const FString& Label)
	{
		if (IsValid(Stale) && !Stale->GetClass()->GetName().StartsWith(TEXT("REINST_"))) return Stale;
		for (TActorIterator<AActor> It(World); It; ++It)
		{
			if (Cast<ILevelInstanceInterface>(*It) && (*It)->GetActorLabel() == Label) return *It;
		}
		return Stale;
	}

	struct FMoveStats { int32 Moved = 0; int32 Duplicated = 0; FString CommitError; };

	/**
	 * Enter edit on LI (unless already editing), move Actors into its level keeping world transforms, then
	 * commit if asked. Uses the engine move first; actors it leaves behind are duplicated into the instance
	 * level and the originals deleted.
	 */
	static bool MoveInto(UWorld* World, ULevelInstanceSubsystem* LIS, ILevelInstanceInterface* LI, const TArray<AActor*>& Actors, bool bCommit, FMoveStats& Out, FString& OutError)
	{
		const bool bWasEditing = LIS->IsEditingLevelInstance(LI);
		if (!bWasEditing)
		{
			FText Reason;
			if (!LI->CanEnterEdit(&Reason)) { OutError = FString::Printf(TEXT("Can't edit: %s"), *Reason.ToString()); return false; }
			if (!LI->EnterEdit()) { OutError = TEXT("EnterEdit failed"); return false; }
		}
		ULevel* Target = LIS->GetLevelInstanceLevel(LI);
		if (!Target) { OutError = TEXT("Level Instance level is not loaded"); return false; }

		TArray<AActor*> Moved;
		LIS->MoveActorsTo(LI, Actors, &Moved);
		Out.Moved = Moved.Num();

		TArray<AActor*> Left;
		for (AActor* A : Actors)
		{
			if (IsValid(A) && A->GetLevel() != Target) Left.Add(A);
		}
		if (Left.Num() > 0)
		{
			UEditorActorSubsystem* EAS = GEditor->GetEditorSubsystem<UEditorActorSubsystem>();
			UEditorActorSubsystem::FActorDuplicateParameters DP;
			DP.LevelOverride = Target;
			TArray<AActor*> ToDelete;
			for (AActor* A : Left)
			{
				AActor* D = EAS->DuplicateActor(A, World, FVector::ZeroVector, DP);
				if (D && D->GetLevel() == Target)
				{
					D->SetActorLabel(A->GetActorLabel());
					ToDelete.Add(A);
					++Out.Duplicated;
				}
			}
			if (ToDelete.Num() > 0) EAS->DestroyActors(ToDelete);
		}

		if (bCommit && !bWasEditing)
		{
			FText Reason;
			if (!LI->CanExitEdit(false, &Reason) || !LI->ExitEdit(false))
			{
				Out.CommitError = FString::Printf(TEXT("Actors added but commit failed: %s. It is still in edit mode."), *Reason.ToString());
			}
		}
		return true;
	}

	/** Pivot for a new instance, same choices as the editor's Create Level Instance dialog. */
	static bool ComputePivot(const TArray<AActor*>& Actors, const FString& Pivot, const FString& PivotActorName, FVector& Out, FString& OutError)
	{
		FBox Box(ForceInit);
		for (AActor* A : Actors)
		{
			Box += GeometryBox(A);
		}
		if (Pivot.Equals(TEXT("center"), ESearchCase::IgnoreCase)) Out = Box.GetCenter();
		else if (Pivot.Equals(TEXT("world_origin"), ESearchCase::IgnoreCase)) Out = FVector::ZeroVector;
		else if (Pivot.Equals(TEXT("actor"), ESearchCase::IgnoreCase))
		{
			AActor* PA = MonolithMeshUtils::FindActorByName(PivotActorName, OutError);
			if (!PA) { OutError = TEXT("pivot_actor: ") + OutError; return false; }
			Out = PA->GetActorLocation();
		}
		else Out = FVector(Box.GetCenter().X, Box.GetCenter().Y, Box.Min.Z);
		return true;
	}

	/** Make Level current for the scope; restores the previous current level. */
	struct FScopedCurrentLevel
	{
		UWorld* World = nullptr;
		ULevel* Prev = nullptr;
		FScopedCurrentLevel(UWorld* InWorld, ULevel* Level) : World(InWorld)
		{
			if (World && Level && World->GetCurrentLevel() != Level)
			{
				Prev = World->GetCurrentLevel();
				World->SetCurrentLevel(Level);
			}
		}
		~FScopedCurrentLevel()
		{
			if (World && Prev) World->SetCurrentLevel(Prev);
		}
	};
}

using namespace MonolithLI;

void FMonolithMeshLevelInstanceActions::RegisterActions(FMonolithToolRegistry& Registry)
{
	auto ActorSet = [](FParamSchemaBuilder& B) -> FParamSchemaBuilder&
	{
		return B
			.Optional(TEXT("actor_names"), TEXT("array"), TEXT("Actor labels/names. Give exactly one of actor_names, use_selection, inside_actor."))
			.Optional(TEXT("use_selection"), TEXT("boolean"), TEXT("Use the current editor selection"), TEXT("false"))
			.Optional(TEXT("inside_actor"), TEXT("string"), TEXT("Every actor whose bounds sit fully inside this actor's bounds (e.g. a marker cube); the marker itself is excluded"))
			.Optional(TEXT("class_filter"), TEXT("string"), TEXT("Comma-separated class names to keep, e.g. StaticMeshActor"))
			.Optional(TEXT("level_filter"), TEXT("string"), TEXT("Keep only actors whose level package contains this text"))
			.Optional(TEXT("exclude_names"), TEXT("array"), TEXT("Actor labels/names to leave out"));
	};

	Registry.RegisterAction(TEXT("mesh"), TEXT("level_instance_list"),
		TEXT("List Level Instances and Packed Level Actors in the editor world: label, class, level, source world, editing state, packed instance counts."),
		FMonolithActionHandler::CreateStatic(&List),
		FParamSchemaBuilder()
			.Optional(TEXT("name_filter"), TEXT("string"), TEXT("Only labels containing this text"))
			.Build());

	{
		FParamSchemaBuilder B;
		B.RequiredAssetPath(TEXT("level_path"), TEXT("New level package, e.g. /Game/Maps/LevelActors/LI_Racks. Must not exist yet."));
		ActorSet(B)
			.Optional(TEXT("type"), TEXT("string"), TEXT("level_instance or packed (Packed Level Actor Blueprint)"), TEXT("level_instance"))
			.Optional(TEXT("blueprint_path"), TEXT("string"), TEXT("Packed only: Blueprint package. Default <level folder>/BPP_<level name>"))
			.Optional(TEXT("pivot"), TEXT("string"), TEXT("center_min_z, center, world_origin or actor"), TEXT("center_min_z"))
			.Optional(TEXT("pivot_actor"), TEXT("string"), TEXT("Pivot actor when pivot=actor"))
			.Optional(TEXT("dest_level"), TEXT("string"), TEXT("Level (short name or package) the new actor goes into. Default: the current level"))
			.Optional(TEXT("label"), TEXT("string"), TEXT("Label for the new actor"))
			.Optional(TEXT("dry_run"), TEXT("boolean"), TEXT("Only report which actors would go in"), TEXT("false"));
		Registry.RegisterAction(TEXT("mesh"), TEXT("level_instance_create"),
			TEXT("Create a Level Instance or Packed Level Actor from world actors without Save As dialogs. Source actors are MOVED into the new level. Saves the new level (and Blueprint), and the engine's commit also saves the levels the actors came from."),
			FMonolithActionHandler::CreateStatic(&Create), B.Build());
	}

	Registry.RegisterAction(TEXT("mesh"), TEXT("level_instance_edit"),
		TEXT("Enter edit mode on a Level Instance or Packed Level Actor. Its level becomes the current level."),
		FMonolithActionHandler::CreateStatic(&Edit),
		FParamSchemaBuilder()
			.Required(TEXT("name"), TEXT("string"), TEXT("Label or name of the Level Instance actor"))
			.Build());

	Registry.RegisterAction(TEXT("mesh"), TEXT("level_instance_commit"),
		TEXT("Leave edit mode: save the edited level (packed actors re-pack their Blueprint), or discard the edits."),
		FMonolithActionHandler::CreateStatic(&Commit),
		FParamSchemaBuilder()
			.Optional(TEXT("name"), TEXT("string"), TEXT("Label or name; default the one being edited"))
			.Optional(TEXT("discard"), TEXT("boolean"), TEXT("Discard the edits instead of saving"), TEXT("false"))
			.Build());

	{
		FParamSchemaBuilder B;
		B.Required(TEXT("name"), TEXT("string"), TEXT("Label or name of the Level Instance actor to add to"));
		ActorSet(B)
			.Optional(TEXT("commit"), TEXT("boolean"), TEXT("Commit (save and re-pack) afterwards"), TEXT("true"))
			.Optional(TEXT("dry_run"), TEXT("boolean"), TEXT("Only report which actors would go in"), TEXT("false"));
		Registry.RegisterAction(TEXT("mesh"), TEXT("level_instance_add_actors"),
			TEXT("Move world actors into an existing Level Instance / Packed Level Actor at their current world transform: enters edit mode, moves, commits. The commit saves the instance level and the levels the actors came from."),
			FMonolithActionHandler::CreateStatic(&AddActors), B.Build());
	}

	Registry.RegisterAction(TEXT("mesh"), TEXT("level_instance_break"),
		TEXT("Break a Level Instance / Packed Level Actor back into loose actors in its level. The level asset is kept."),
		FMonolithActionHandler::CreateStatic(&Break),
		FParamSchemaBuilder()
			.Required(TEXT("name"), TEXT("string"), TEXT("Label or name of the Level Instance actor"))
			.Optional(TEXT("levels"), TEXT("number"), TEXT("Nesting levels to break"), TEXT("1"))
			.Optional(TEXT("keep_folders"), TEXT("boolean"), TEXT("Put the actors under an outliner folder named after the instance"), TEXT("false"))
			.Build());

	Registry.RegisterAction(TEXT("mesh"), TEXT("level_instance_repack"),
		TEXT("Rebuild a Packed Level Actor Blueprint from its source level and save it (e.g. after the level was changed outside edit mode)."),
		FMonolithActionHandler::CreateStatic(&Repack),
		FParamSchemaBuilder()
			.Required(TEXT("name"), TEXT("string"), TEXT("Label or name of the Packed Level Actor"))
			.Build());

	Registry.RegisterAction(TEXT("mesh"), TEXT("level_instance_set_external_actors"),
		TEXT("Switch a Level Instance's level between actors stored inside the .umap (external=false) and one file per actor under __ExternalActors__ (external=true). Enters edit mode, converts, commits (saves). Returns the old external actor files, which are left on disk for you to delete."),
		FMonolithActionHandler::CreateStatic(&SetExternalActors),
		FParamSchemaBuilder()
			.Required(TEXT("name"), TEXT("string"), TEXT("Label or name of the Level Instance / Packed Level Actor"))
			.Optional(TEXT("external"), TEXT("boolean"), TEXT("true = one file per actor, false = actors inside the .umap"), TEXT("false"))
			.Build());
}

// ---------------------------------------------------------------------------------------------------------------------

FMonolithActionResult FMonolithMeshLevelInstanceActions::List(const TSharedPtr<FJsonObject>& Params)
{
	UWorld* World = MonolithMeshUtils::GetEditorWorld();
	if (!World) return FMonolithActionResult::Error(TEXT("No editor world available"));
	ULevelInstanceSubsystem* LIS = Subsystem(World);

	FString Filter;
	Params->TryGetStringField(TEXT("name_filter"), Filter);

	TArray<TSharedPtr<FJsonValue>> Items;
	for (TActorIterator<AActor> It(World); It; ++It)
	{
		if (!Cast<ILevelInstanceInterface>(*It)) continue;
		if (!Filter.IsEmpty() && !(*It)->GetActorLabel().Contains(Filter)) continue;
		Items.Add(MakeShared<FJsonValueObject>(Describe(LIS, *It)));
	}

	auto R = MakeShared<FJsonObject>();
	R->SetNumberField(TEXT("count"), Items.Num());
	R->SetArrayField(TEXT("level_instances"), Items);
	if (LIS && LIS->GetEditingLevelInstance())
	{
		R->SetStringField(TEXT("editing"), Cast<AActor>(LIS->GetEditingLevelInstance())->GetActorLabel());
	}
	return FMonolithActionResult::Success(R);
}

FMonolithActionResult FMonolithMeshLevelInstanceActions::Create(const TSharedPtr<FJsonObject>& Params)
{
	UWorld* World = MonolithMeshUtils::GetEditorWorld();
	ULevelInstanceSubsystem* LIS = Subsystem(World);
	if (!LIS) return FMonolithActionResult::Error(TEXT("No editor world / LevelInstanceSubsystem"));
	if (LIS->GetEditingLevelInstance())
	{
		return FMonolithActionResult::Error(TEXT("A Level Instance is in edit mode; commit or discard it first (level_instance_commit)"));
	}

	FString LevelPath, Type, BlueprintPath, Pivot, PivotActorName, DestLevel, Label;
	Params->TryGetStringField(TEXT("level_path"), LevelPath);
	Params->TryGetStringField(TEXT("type"), Type);
	Params->TryGetStringField(TEXT("blueprint_path"), BlueprintPath);
	Params->TryGetStringField(TEXT("pivot"), Pivot);
	Params->TryGetStringField(TEXT("pivot_actor"), PivotActorName);
	Params->TryGetStringField(TEXT("dest_level"), DestLevel);
	Params->TryGetStringField(TEXT("label"), Label);
	bool bDry = false;
	Params->TryGetBoolField(TEXT("dry_run"), bDry);

	const bool bPacked = Type.Equals(TEXT("packed"), ESearchCase::IgnoreCase) || Type.Equals(TEXT("PackedLevelActor"), ESearchCase::IgnoreCase);
	if (!FPackageName::IsValidLongPackageName(LevelPath))
	{
		return FMonolithActionResult::Error(FString::Printf(TEXT("level_path '%s' is not a valid package path (/Game/...)"), *LevelPath));
	}
	if (FPackageName::DoesPackageExist(LevelPath))
	{
		return FMonolithActionResult::Error(FString::Printf(TEXT("%s already exists; pick a new level_path"), *LevelPath));
	}
	if (bPacked && BlueprintPath.IsEmpty())
	{
		BlueprintPath = FPackageName::GetLongPackagePath(LevelPath) / (FPackedLevelActorBuilder::GetPackedBPPrefix() + FPackageName::GetShortName(LevelPath));
	}
	if (bPacked && FPackageName::DoesPackageExist(BlueprintPath))
	{
		return FMonolithActionResult::Error(FString::Printf(TEXT("%s already exists; pick a new blueprint_path"), *BlueprintPath));
	}

	TArray<AActor*> Actors;
	FString Err;
	if (!CollectActors(World, Params, Actors, Err)) return FMonolithActionResult::Error(Err);

	FText Reason;
	if (!LIS->CanCreateLevelInstanceFrom(Actors, &Reason))
	{
		return FMonolithActionResult::Error(FString::Printf(TEXT("Engine refuses: %s"), *Reason.ToString()));
	}

	ULevel* Dest = nullptr;
	if (!DestLevel.IsEmpty())
	{
		Dest = FindLevel(World, DestLevel);
		if (!Dest) return FMonolithActionResult::Error(FString::Printf(TEXT("dest_level '%s' not found among loaded levels"), *DestLevel));
	}

	// Report what goes in (and, for packed, what the packer will ignore).
	TMap<FString, int32> ByClass, ByLevel;
	for (AActor* A : Actors)
	{
		ByClass.FindOrAdd(A->GetClass()->GetName())++;
		ByLevel.FindOrAdd(LevelName(A))++;
	}
	auto R = MakeShared<FJsonObject>();
	R->SetNumberField(TEXT("actor_count"), Actors.Num());
	auto ClassObj = MakeShared<FJsonObject>();
	for (auto& P : ByClass) ClassObj->SetNumberField(P.Key, P.Value);
	auto LevelObj = MakeShared<FJsonObject>();
	for (auto& P : ByLevel) LevelObj->SetNumberField(P.Key, P.Value);
	R->SetObjectField(TEXT("by_class"), ClassObj);
	R->SetObjectField(TEXT("by_level"), LevelObj);
	if (bPacked)
	{
		TArray<TSharedPtr<FJsonValue>> NotPacked;
		for (AActor* A : Actors)
		{
			TArray<UStaticMeshComponent*> SMs;
			A->GetComponents(SMs);
			if (SMs.Num() == 0) NotPacked.Add(MakeShared<FJsonValueString>(A->GetActorLabel()));
		}
		if (NotPacked.Num() > 0)
		{
			R->SetArrayField(TEXT("not_packable"), NotPacked);
			R->SetStringField(TEXT("warning"), TEXT("Actors without static mesh components move into the level but don't show in the packed Blueprint"));
		}
	}
	if (bDry)
	{
		TArray<TSharedPtr<FJsonValue>> Names;
		for (AActor* A : Actors) Names.Add(MakeShared<FJsonValueString>(A->GetActorLabel()));
		R->SetArrayField(TEXT("actors"), Names);
		R->SetBoolField(TEXT("dry_run"), true);
		return FMonolithActionResult::Success(R);
	}

	// The engine's CreateLevelInstanceFrom always opens "Save Level As" in 5.8, so build it ourselves:
	// empty level asset -> Level Instance actor at the pivot -> move the actors in through edit mode -> commit.
	FVector PivotLoc;
	if (!ComputePivot(Actors, Pivot, PivotActorName, PivotLoc, Err)) return FMonolithActionResult::Error(Err);

	UWorldFactory* Factory = NewObject<UWorldFactory>();
	IAssetTools& AssetTools = FModuleManager::LoadModuleChecked<FAssetToolsModule>("AssetTools").Get();
	UObject* NewWorld = AssetTools.CreateAsset(FPackageName::GetShortName(LevelPath), FPackageName::GetLongPackagePath(LevelPath), UWorld::StaticClass(), Factory);
	if (!NewWorld) return FMonolithActionResult::Error(FString::Printf(TEXT("Could not create level asset %s"), *LevelPath));
	if (!UEditorLoadingAndSavingUtils::SavePackages({ NewWorld->GetOutermost() }, false))
	{
		return FMonolithActionResult::Error(FString::Printf(TEXT("Could not save new level %s"), *LevelPath));
	}

	ULevel* SpawnLevel = Dest ? Dest : World->GetCurrentLevel();
	AActor* LIActor = GEditor->AddActor(SpawnLevel, ALevelInstance::StaticClass(), FTransform(PivotLoc));
	ILevelInstanceInterface* LI = Cast<ILevelInstanceInterface>(LIActor);
	if (!LI) return FMonolithActionResult::Error(TEXT("Spawning the Level Instance actor failed"));
	LIActor->SetActorLabel(FPackageName::GetShortName(LevelPath));
	LI->SetWorldAsset(TSoftObjectPtr<UWorld>(Cast<UWorld>(NewWorld)));
	LI->UpdateLevelInstanceFromWorldAsset();
	LIS->BlockLoadLevelInstance(LI);

	FMoveStats Stats;
	if (!MoveInto(World, LIS, LI, Actors, /*bCommit*/ true, Stats, Err))
	{
		return FMonolithActionResult::Error(FString::Printf(TEXT("Level %s and its actor were created, but moving the actors in failed: %s"), *LevelPath, *Err));
	}
	R->SetNumberField(TEXT("moved"), Stats.Moved);
	R->SetNumberField(TEXT("duplicated_then_deleted"), Stats.Duplicated);
	if (!Stats.CommitError.IsEmpty())
	{
		R->SetStringField(TEXT("error"), Stats.CommitError);
		R->SetObjectField(TEXT("actor"), Describe(LIS, LIActor));
		return FMonolithActionResult::Success(R);
	}
	R->SetStringField(TEXT("level_path"), LevelPath);

	AActor* Result = LIActor;
	if (bPacked)
	{
		const FString BPObject = BlueprintPath + TEXT(".") + FPackageName::GetShortName(BlueprintPath);
		TSoftObjectPtr<UBlueprint> BPAsset{ FSoftObjectPath(BPObject) };
		// Pack from the saved world asset (what the editor's Create Packed Level Actor does); packing the live,
		// just-committed instance fails in 5.8.
		// The builder opens "Save Asset As" when the Blueprint doesn't exist yet, so create and save it first.
		UBlueprint* NewBP = FPackedLevelActorBuilder::CreatePackedLevelActorBlueprint(BPAsset, LI->GetWorldAsset(), /*bInCompile*/ true);
		if (!NewBP || !UEditorLoadingAndSavingUtils::SavePackages({ NewBP->GetOutermost() }, false))
		{
			R->SetStringField(TEXT("error"), FString::Printf(TEXT("Level Instance created, but creating Blueprint %s failed. The Level Instance actor was kept."), *BlueprintPath));
			R->SetStringField(TEXT("actor_label"), LIActor->GetActorLabel());
			return FMonolithActionResult::Success(R);
		}
		TSharedPtr<FPackedLevelActorBuilder> Builder = FPackedLevelActorBuilder::CreateDefaultBuilder();
		if (!Builder->CreateOrUpdateBlueprint(LI->GetWorldAsset(), BPAsset, /*bCheckoutAndSave*/ true, /*bPromptForSave*/ false))
		{
			R->SetStringField(TEXT("error"), TEXT("Level Instance created, but packing the Blueprint failed. The Level Instance actor was kept."));
			R->SetStringField(TEXT("actor_label"), LIActor->GetActorLabel());
			return FMonolithActionResult::Success(R);
		}
		UBlueprint* BP = BPAsset.LoadSynchronous();
		if (!BP || !BP->GeneratedClass)
		{
			return FMonolithActionResult::Error(FString::Printf(TEXT("Blueprint %s was not created"), *BPObject));
		}
		ULevel* Level = LIActor->GetLevel();
		const FTransform T = LIActor->GetActorTransform();
		const FName Folder = LIActor->GetFolderPath();
		AActor* Packed = GEditor->AddActor(Level, BP->GeneratedClass, T);
		if (!Packed) return FMonolithActionResult::Error(TEXT("Blueprint packed, but spawning the Packed Level Actor failed"));
		Packed->SetFolderPath(Folder);
		World->EditorDestroyActor(LIActor, true);
		R->SetStringField(TEXT("blueprint_path"), BlueprintPath);
		Result = Packed;
	}

	if (!Label.IsEmpty()) Result->SetActorLabel(Label);
	R->SetObjectField(TEXT("actor"), Describe(LIS, Result));
	R->SetStringField(TEXT("note"), TEXT("The engine's commit saved the new level and the levels the actors came from."));
	return FMonolithActionResult::Success(R);
}

FMonolithActionResult FMonolithMeshLevelInstanceActions::Edit(const TSharedPtr<FJsonObject>& Params)
{
	UWorld* World = MonolithMeshUtils::GetEditorWorld();
	ULevelInstanceSubsystem* LIS = Subsystem(World);
	if (!LIS) return FMonolithActionResult::Error(TEXT("No editor world / LevelInstanceSubsystem"));
	FString Name, Err;
	Params->TryGetStringField(TEXT("name"), Name);
	AActor* A = nullptr;
	ILevelInstanceInterface* LI = FindLI(World, Name, A, Err);
	if (!LI) return FMonolithActionResult::Error(Err);
	if (LIS->IsEditingLevelInstance(LI)) return FMonolithActionResult::Success(Describe(LIS, A));
	FText Reason;
	if (!LI->CanEnterEdit(&Reason)) return FMonolithActionResult::Error(FString::Printf(TEXT("Can't edit: %s"), *Reason.ToString()));
	if (!LI->EnterEdit()) return FMonolithActionResult::Error(TEXT("EnterEdit failed"));
	return FMonolithActionResult::Success(Describe(LIS, A));
}

FMonolithActionResult FMonolithMeshLevelInstanceActions::Commit(const TSharedPtr<FJsonObject>& Params)
{
	UWorld* World = MonolithMeshUtils::GetEditorWorld();
	ULevelInstanceSubsystem* LIS = Subsystem(World);
	if (!LIS) return FMonolithActionResult::Error(TEXT("No editor world / LevelInstanceSubsystem"));
	FString Name, Err;
	bool bDiscard = false;
	Params->TryGetStringField(TEXT("name"), Name);
	Params->TryGetBoolField(TEXT("discard"), bDiscard);

	AActor* A = nullptr;
	ILevelInstanceInterface* LI = nullptr;
	if (Name.IsEmpty())
	{
		LI = LIS->GetEditingLevelInstance();
		A = Cast<AActor>(LI);
		if (!LI) return FMonolithActionResult::Error(TEXT("No Level Instance is in edit mode"));
	}
	else
	{
		LI = FindLI(World, Name, A, Err);
		if (!LI) return FMonolithActionResult::Error(Err);
	}
	if (!LIS->IsEditingLevelInstance(LI)) return FMonolithActionResult::Error(TEXT("That Level Instance is not in edit mode"));

	const bool bWasDirty = LI->IsDirty();
	const FString Label = A->GetActorLabel();
	FText Reason;
	if (!LI->CanExitEdit(bDiscard, &Reason)) return FMonolithActionResult::Error(FString::Printf(TEXT("Can't commit: %s"), *Reason.ToString()));
	if (!LI->ExitEdit(bDiscard)) return FMonolithActionResult::Error(TEXT("ExitEdit failed"));

	auto R = Describe(LIS, Refresh(World, A, Label));
	R->SetBoolField(TEXT("had_changes"), bWasDirty);
	R->SetBoolField(TEXT("discarded"), bDiscard);
	return FMonolithActionResult::Success(R);
}

FMonolithActionResult FMonolithMeshLevelInstanceActions::AddActors(const TSharedPtr<FJsonObject>& Params)
{
	UWorld* World = MonolithMeshUtils::GetEditorWorld();
	ULevelInstanceSubsystem* LIS = Subsystem(World);
	if (!LIS) return FMonolithActionResult::Error(TEXT("No editor world / LevelInstanceSubsystem"));
	FString Name, Err;
	Params->TryGetStringField(TEXT("name"), Name);
	bool bCommit = true, bDry = false;
	Params->TryGetBoolField(TEXT("commit"), bCommit);
	Params->TryGetBoolField(TEXT("dry_run"), bDry);

	AActor* LIActor = nullptr;
	ILevelInstanceInterface* LI = FindLI(World, Name, LIActor, Err);
	if (!LI) return FMonolithActionResult::Error(Err);
	if (ILevelInstanceInterface* Other = LIS->GetEditingLevelInstance(); Other && Other != LI)
	{
		return FMonolithActionResult::Error(TEXT("Another Level Instance is in edit mode; commit it first"));
	}

	// Collect before entering edit mode; actors already inside this instance are skipped.
	TArray<AActor*> Actors;
	if (!CollectActors(World, Params, Actors, Err)) return FMonolithActionResult::Error(Err);
	Actors.RemoveAll([&](AActor* A) { return A == LIActor || LIS->GetOwningLevelInstance(A->GetLevel()) == LI; });
	if (Actors.Num() == 0) return FMonolithActionResult::Error(TEXT("No actors to add (all matches are already inside it)"));
	if (bDry)
	{
		auto R = MakeShared<FJsonObject>();
		TArray<TSharedPtr<FJsonValue>> Names;
		for (AActor* A : Actors) Names.Add(MakeShared<FJsonValueString>(A->GetActorLabel()));
		R->SetArrayField(TEXT("actors"), Names);
		R->SetBoolField(TEXT("dry_run"), true);
		return FMonolithActionResult::Success(R);
	}

	const FString Label = LIActor->GetActorLabel();
	FMoveStats Stats;
	if (!MoveInto(World, LIS, LI, Actors, bCommit, Stats, Err)) return FMonolithActionResult::Error(Err);
	LIActor = Refresh(World, LIActor, Label);

	auto R = MakeShared<FJsonObject>();
	R->SetNumberField(TEXT("requested"), Actors.Num());
	R->SetNumberField(TEXT("moved"), Stats.Moved);
	R->SetNumberField(TEXT("duplicated_then_deleted"), Stats.Duplicated);
	if (!Stats.CommitError.IsEmpty()) R->SetStringField(TEXT("warning"), Stats.CommitError);
	R->SetObjectField(TEXT("actor"), Describe(LIS, LIActor));
	R->SetStringField(TEXT("note"), bCommit ? TEXT("The engine's commit saved the instance level and the levels the actors came from.") : TEXT("Still in edit mode; level_instance_commit saves (including the levels the actors came from)."));
	return FMonolithActionResult::Success(R);
}

FMonolithActionResult FMonolithMeshLevelInstanceActions::Break(const TSharedPtr<FJsonObject>& Params)
{
	UWorld* World = MonolithMeshUtils::GetEditorWorld();
	ULevelInstanceSubsystem* LIS = Subsystem(World);
	if (!LIS) return FMonolithActionResult::Error(TEXT("No editor world / LevelInstanceSubsystem"));
	FString Name, Err;
	Params->TryGetStringField(TEXT("name"), Name);
	double Levels = 1;
	Params->TryGetNumberField(TEXT("levels"), Levels);
	bool bKeepFolders = false;
	Params->TryGetBoolField(TEXT("keep_folders"), bKeepFolders);

	AActor* A = nullptr;
	ILevelInstanceInterface* LI = FindLI(World, Name, A, Err);
	if (!LI) return FMonolithActionResult::Error(Err);
	if (!LIS->CanBreakLevelInstance(LI)) return FMonolithActionResult::Error(TEXT("The engine can't break this one (in edit mode, or not loaded?)"));

	const FString Level = LevelName(A);
	TArray<AActor*> Out;
	if (!LIS->BreakLevelInstance(LI, FMath::Max(1, int32(Levels)), &Out, bKeepFolders ? ELevelInstanceBreakFlags::KeepFolders : ELevelInstanceBreakFlags::None))
	{
		return FMonolithActionResult::Error(TEXT("BreakLevelInstance failed (see Output Log)"));
	}
	auto R = MakeShared<FJsonObject>();
	R->SetNumberField(TEXT("actors_out"), Out.Num());
	R->SetStringField(TEXT("level"), Out.Num() ? LevelName(Out[0]) : Level);
	R->SetStringField(TEXT("note"), TEXT("The level/Blueprint assets were not deleted."));
	return FMonolithActionResult::Success(R);
}

FMonolithActionResult FMonolithMeshLevelInstanceActions::Repack(const TSharedPtr<FJsonObject>& Params)
{
	UWorld* World = MonolithMeshUtils::GetEditorWorld();
	ULevelInstanceSubsystem* LIS = Subsystem(World);
	if (!LIS) return FMonolithActionResult::Error(TEXT("No editor world / LevelInstanceSubsystem"));
	FString Name, Err;
	Params->TryGetStringField(TEXT("name"), Name);
	AActor* A = nullptr;
	ILevelInstanceInterface* LI = FindLI(World, Name, A, Err);
	if (!LI) return FMonolithActionResult::Error(Err);
	APackedLevelActor* P = Cast<APackedLevelActor>(A);
	if (!P) return FMonolithActionResult::Error(TEXT("Not a Packed Level Actor"));
	UBlueprint* BP = P->GetRootBlueprint();
	if (!BP) return FMonolithActionResult::Error(TEXT("Packed Level Actor has no Blueprint"));

	TSharedPtr<FPackedLevelActorBuilder> Builder = FPackedLevelActorBuilder::CreateDefaultBuilder();
	if (!Builder->CreateOrUpdateBlueprint(LI->GetWorldAsset(), TSoftObjectPtr<UBlueprint>(BP), true, false))
	{
		return FMonolithActionResult::Error(TEXT("Re-pack failed (see Output Log)"));
	}
	return FMonolithActionResult::Success(Describe(LIS, A));
}

FMonolithActionResult FMonolithMeshLevelInstanceActions::SetExternalActors(const TSharedPtr<FJsonObject>& Params)
{
	UWorld* World = MonolithMeshUtils::GetEditorWorld();
	ULevelInstanceSubsystem* LIS = Subsystem(World);
	if (!LIS) return FMonolithActionResult::Error(TEXT("No editor world / LevelInstanceSubsystem"));
	FString Name, Err;
	bool bExternal = false;
	Params->TryGetStringField(TEXT("name"), Name);
	Params->TryGetBoolField(TEXT("external"), bExternal);
	AActor* A = nullptr;
	ILevelInstanceInterface* LI = FindLI(World, Name, A, Err);
	if (!LI) return FMonolithActionResult::Error(Err);
	if (ILevelInstanceInterface* Other = LIS->GetEditingLevelInstance(); Other && Other != LI)
	{
		return FMonolithActionResult::Error(TEXT("Another Level Instance is in edit mode; commit it first"));
	}
	const FString Label = A->GetActorLabel();
	if (!LIS->IsEditingLevelInstance(LI))
	{
		FText Reason;
		if (!LI->CanEnterEdit(&Reason)) return FMonolithActionResult::Error(FString::Printf(TEXT("Can't edit: %s"), *Reason.ToString()));
		if (!LI->EnterEdit()) return FMonolithActionResult::Error(TEXT("EnterEdit failed"));
	}
	ULevel* Level = LIS->GetLevelInstanceLevel(LI);
	if (!Level) return FMonolithActionResult::Error(TEXT("Level Instance level is not loaded"));

	const bool bWas = Level->IsUsingExternalActors();
	TArray<TSharedPtr<FJsonValue>> OldFiles;
	int32 NumActors = 0;
	for (AActor* Act : Level->Actors)
	{
		if (!Act) continue;
		++NumActors;
		if (UPackage* P = Act->GetExternalPackage())
		{
			OldFiles.Add(MakeShared<FJsonValueString>(FPackageName::LongPackageNameToFilename(P->GetName(), FPackageName::GetAssetPackageExtension())));
		}
	}

	// Convert when the level flag or any actor's packaging doesn't match the request.
	const bool bChanged = bWas != bExternal || (bExternal ? OldFiles.Num() < NumActors : OldFiles.Num() > 0);
	if (bChanged)
	{
		Level->ConvertAllActorsToPackaging(bExternal);
		Level->SetUseExternalActors(bExternal);
		Level->MarkPackageDirty();
	}

	FText Reason;
	if (!LI->CanExitEdit(false, &Reason)) return FMonolithActionResult::Error(FString::Printf(TEXT("Converted but can't commit: %s"), *Reason.ToString()));
	if (!LI->ExitEdit(false)) return FMonolithActionResult::Error(TEXT("Converted but ExitEdit failed"));

	auto R = Describe(LIS, Refresh(World, A, Label));
	R->SetBoolField(TEXT("was_external"), bWas);
	R->SetBoolField(TEXT("external"), bExternal);
	R->SetBoolField(TEXT("changed"), bChanged);
	R->SetNumberField(TEXT("level_actors"), NumActors);
	R->SetArrayField(TEXT("old_external_files"), bExternal ? TArray<TSharedPtr<FJsonValue>>() : OldFiles);
	return FMonolithActionResult::Success(R);
}
