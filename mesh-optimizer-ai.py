bl_info = {
    "name": "AI Mesh Optimizer",
    "author": "Game Asset Pipeline",
    "version": (1, 0, 0),
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar (N) > AI Mesh",
    "description": "Nettoie et décime les meshes générés par IA (Hunyuan, Tripo, Meshy...) pour la production",
    "category": "Mesh",
}

import bpy
from bpy.props import FloatProperty, BoolProperty, PointerProperty
from bpy.types import Operator, Panel, PropertyGroup


# ---------------------------------------------------------------------
# PROPERTIES
# ---------------------------------------------------------------------

class AIMeshOptimizerProps(PropertyGroup):
    merge_distance: FloatProperty(
        name="Merge Distance",
        description="Distance de fusion des vertices doublons (plus petit = plus conservateur)",
        default=0.0001,
        min=0.00001,
        max=0.1,
        precision=5,
        step=0.01,
    )

    decimate_ratio: FloatProperty(
        name="Decimate Ratio",
        description="Ratio de décimation (0.1 = 10% des faces conservées). Commence à 0.1, descends progressivement.",
        default=0.1,
        min=0.01,
        max=1.0,
        precision=3,
    )

    remove_existing_decimate: BoolProperty(
        name="Remove existing Decimate modifiers",
        description="Supprime les modifiers Decimate déjà présents avant de commencer",
        default=True,
    )

    do_merge: BoolProperty(
        name="Merge by Distance",
        description="Fusionne les vertices doublons",
        default=True,
    )

    do_delete_loose: BoolProperty(
        name="Delete Loose",
        description="Supprime les vertices/edges/faces orphelins",
        default=True,
    )

    do_recalc_normals: BoolProperty(
        name="Recalculate Normals",
        description="Recalcule les normales vers l'extérieur (Shift+N)",
        default=True,
    )

    do_decimate: BoolProperty(
        name="Add Decimate",
        description="Ajoute un modifier Decimate (non appliqué pour pouvoir ajuster)",
        default=True,
    )

    apply_decimate: BoolProperty(
        name="Apply Decimate",
        description="Applique directement le Decimate (irréversible — préviewz d'abord)",
        default=False,
    )


# ---------------------------------------------------------------------
# OPERATOR
# ---------------------------------------------------------------------

class MESH_OT_optimize_ai(Operator):
    bl_idname = "mesh.optimize_ai"
    bl_label = "Optimize AI Mesh"
    bl_description = "Lance le workflow complet : nettoyage + décimation"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.active_object is not None and context.active_object.type == 'MESH'

    def execute(self, context):
        props = context.scene.ai_mesh_optimizer
        obj = context.active_object

        # Assure-toi d'être en Object Mode au départ
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        # Stats avant
        verts_before = len(obj.data.vertices)
        faces_before = len(obj.data.polygons)

        # 1. Retirer les Decimate existants
        if props.remove_existing_decimate:
            removed = 0
            for mod in list(obj.modifiers):
                if mod.type == 'DECIMATE':
                    obj.modifiers.remove(mod)
                    removed += 1
            if removed:
                self.report({'INFO'}, f"Removed {removed} existing Decimate modifier(s)")

        # 2-4. Nettoyage en Edit Mode
        if props.do_merge or props.do_delete_loose or props.do_recalc_normals:
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')

            if props.do_merge:
                bpy.ops.mesh.remove_doubles(threshold=props.merge_distance)

            if props.do_delete_loose:
                bpy.ops.mesh.delete_loose()

            if props.do_recalc_normals:
                bpy.ops.mesh.normals_make_consistent(inside=False)

            bpy.ops.object.mode_set(mode='OBJECT')

        # 5. Ajouter le Decimate
        if props.do_decimate:
            decimate = obj.modifiers.new(name="AI_Decimate", type='DECIMATE')
            decimate.decimate_type = 'COLLAPSE'
            decimate.ratio = props.decimate_ratio
            decimate.use_collapse_triangulate = False

            if props.apply_decimate:
                bpy.ops.object.modifier_apply(modifier=decimate.name)

        # Stats après
        verts_after = len(obj.data.vertices)
        faces_after = len(obj.data.polygons)

        reduction_v = (1 - verts_after / max(verts_before, 1)) * 100
        reduction_f = (1 - faces_after / max(faces_before, 1)) * 100

        msg = (
            f"Verts: {verts_before:,} → {verts_after:,} (-{reduction_v:.1f}%) | "
            f"Faces: {faces_before:,} → {faces_after:,} (-{reduction_f:.1f}%)"
        )
        if props.do_decimate and not props.apply_decimate:
            msg += " | Decimate non appliqué (preview)"

        self.report({'INFO'}, msg)
        return {'FINISHED'}


class MESH_OT_apply_decimate(Operator):
    bl_idname = "mesh.apply_ai_decimate"
    bl_label = "Apply AI Decimate"
    bl_description = "Applique le modifier Decimate ajouté par cet addon"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        if not obj or obj.type != 'MESH':
            return False
        return any(m.type == 'DECIMATE' for m in obj.modifiers)

    def execute(self, context):
        obj = context.active_object
        applied = 0
        for mod in list(obj.modifiers):
            if mod.type == 'DECIMATE':
                bpy.ops.object.modifier_apply(modifier=mod.name)
                applied += 1
        self.report({'INFO'}, f"Applied {applied} Decimate modifier(s)")
        return {'FINISHED'}


class MESH_OT_show_stats(Operator):
    bl_idname = "mesh.ai_show_stats"
    bl_label = "Show Mesh Stats"
    bl_description = "Affiche les statistiques du mesh actif"

    @classmethod
    def poll(cls, context):
        return context.active_object is not None and context.active_object.type == 'MESH'

    def execute(self, context):
        obj = context.active_object
        mesh = obj.data
        tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
        self.report(
            {'INFO'},
            f"{obj.name}: {len(mesh.vertices):,} verts | "
            f"{len(mesh.polygons):,} faces | ~{tris:,} tris"
        )
        return {'FINISHED'}


# ---------------------------------------------------------------------
# UI PANEL
# ---------------------------------------------------------------------

class VIEW3D_PT_ai_mesh_optimizer(Panel):
    bl_label = "AI Mesh Optimizer"
    bl_idname = "VIEW3D_PT_ai_mesh_optimizer"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "AI Mesh"

    def draw(self, context):
        layout = self.layout
        props = context.scene.ai_mesh_optimizer
        obj = context.active_object

        # Header info
        box = layout.box()
        if obj and obj.type == 'MESH':
            box.label(text=f"Active: {obj.name}", icon='MESH_DATA')
            row = box.row()
            row.label(text=f"Faces: {len(obj.data.polygons):,}")
            row.operator("mesh.ai_show_stats", text="", icon='INFO')
        else:
            box.label(text="No mesh selected", icon='ERROR')

        layout.separator()

        # Cleanup section
        col = layout.column(align=True)
        col.label(text="Cleanup steps:", icon='BRUSH_DATA')
        col.prop(props, "remove_existing_decimate")
        col.prop(props, "do_merge")
        if props.do_merge:
            col.prop(props, "merge_distance")
        col.prop(props, "do_delete_loose")
        col.prop(props, "do_recalc_normals")

        layout.separator()

        # Decimate section
        col = layout.column(align=True)
        col.label(text="Decimate:", icon='MOD_DECIM')
        col.prop(props, "do_decimate")
        if props.do_decimate:
            col.prop(props, "decimate_ratio", slider=True)
            col.prop(props, "apply_decimate")
            if props.apply_decimate:
                col.label(text="⚠ Irréversible !", icon='ERROR')

        layout.separator()

        # Big run button
        row = layout.row()
        row.scale_y = 1.6
        row.operator("mesh.optimize_ai", text="🚀 Optimize", icon='PLAY')

        # Apply button (separate, useful after previewing)
        layout.operator("mesh.apply_ai_decimate", text="Apply Decimate", icon='CHECKMARK')

        # Presets info
        layout.separator()
        box = layout.box()
        box.label(text="Presets ratio:", icon='PRESET')
        col = box.column(align=True)
        col.label(text="• 0.10 → ~150k (safe)")
        col.label(text="• 0.05 → ~75k (game-ready)")
        col.label(text="• 0.02 → ~30k (mobile)")


# ---------------------------------------------------------------------
# REGISTER
# ---------------------------------------------------------------------

classes = (
    AIMeshOptimizerProps,
    MESH_OT_optimize_ai,
    MESH_OT_apply_decimate,
    MESH_OT_show_stats,
    VIEW3D_PT_ai_mesh_optimizer,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.ai_mesh_optimizer = PointerProperty(type=AIMeshOptimizerProps)


def unregister():
    del bpy.types.Scene.ai_mesh_optimizer
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()