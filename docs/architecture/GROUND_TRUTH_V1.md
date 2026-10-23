# Ground-Truth Assembly Schema v1

## Purpose

The ground-truth schema records a solved fragment assembly without depending on
Blender, Open3D, a dataset directory layout, or a particular evaluation backend.

## Required semantics

- Every document declares `schema_version = 1`, one assembly frame, one length
  unit, and an explicit coordinate convention.
- Every fragment has a stable identifier, a portable mesh reference, and one
  rigid `Transform3D` from its source frame to the assembly frame.
- Rotation uses the project-wide normalized scalar-first quaternion order
  `(w, x, y, z)`.
- Units and frames are never inferred from numeric values.
- A source-format label may identify the imported external representation, but
  it does not change the neutral semantics.

## RePAIR compatibility

The RePAIR JSON observed at commit
`b4bb2c72aca008f0ebae54c3958a57fd332d053e` is a top-level mapping from fragment
names to `location`, `rotation_euler`, and scalar-first `rotation_quaternion`.
The public scripts set Blender's displayed length unit to millimetres, center a
mesh, apply XYZ Euler rotations, and then translate it. The JSON itself carries
neither a schema version nor units and frame identifiers.

The local adapter therefore requires the caller to supply the dataset unit and
target frame. It consumes `location` and `rotation_quaternion`, normalizes the
quaternion, and retains the upstream format only as provenance. No upstream code
is copied because the repository has no explicit licence.
