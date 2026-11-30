"""Bounded STL/core-3MF reader for approved library models. Never executes project code."""
from collections import Counter
import hashlib
import io
import math
from pathlib import PurePosixPath
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
CORE = 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'
IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
MAX_FACETS = 250000

def mesh_stats(vertices, faces):
    if not (vertices and faces and (len(faces) <= MAX_FACETS)):
        raise ValueError('Maillage vide ou trop complexe.')
    edges = Counter()
    volume = 0.0
    for a, b, c in faces:
        if not (len({a, b, c}) == 3 and all((0 <= index < len(vertices) for index in (a, b, c)))):
            raise ValueError('Model refused: a triangle refers to missing or repeated vertices.')
        for x, y in ((a, b), (b, c), (c, a)):
            edges[tuple(sorted((x, y)))] += 1
        p, q, r = (vertices[index] for index in (a, b, c))
        if not all((math.isfinite(value) and abs(value) < 100000 for point in (p, q, r) for value in point)):
            raise ValueError('Model refused: a vertex has an invalid or huge coordinate.')
        volume += (p[0] * (q[1] * r[2] - q[2] * r[1]) + p[1] * (q[2] * r[0] - q[0] * r[2]) + p[2] * (q[0] * r[1] - q[1] * r[0])) / 6
    if not all((count == 2 for count in edges.values())):
        raise ValueError('Maillage non fermé : corriger la CAO avant de trancher.')
    if not volume > 0:
        raise ValueError('Volume orienté nul ou inversé.')
    low = [min((vertex[axis] for vertex in vertices)) for axis in range(3)]
    high = [max((vertex[axis] for vertex in vertices)) for axis in range(3)]
    return {'triangles': len(faces), 'volume_mm3': round(volume, 4), 'bounds_min_mm': low, 'bounds_max_mm': high}

def welded(points, faces=None):
    unique = []
    index = {}
    mapping = []
    for point in points:
        key = tuple((round(float(value), 6) for value in point))
        if key not in index:
            index[key] = len(unique)
            unique.append(key)
        mapping.append(index[key])
    if faces is None:
        if not len(mapping) % 3 == 0:
            raise ValueError('Model refused: the vertex list is incomplete.')
        faces = [tuple(mapping[i:i + 3]) for i in range(0, len(mapping), 3)]
    else:
        faces = [tuple((mapping[index] for index in face)) for face in faces]
    # Real exports often hold zero-area triangles whose corners merge once welded.
    # They carry no surface, so dropping them keeps the mesh closed instead of refusing it.
    faces = [face for face in faces if len(set(face)) == 3]
    return (unique, faces)

def read_stl(data):
    if len(data) >= 84 and len(data) == 84 + 50 * struct.unpack_from('<I', data, 80)[0]:
        count = struct.unpack_from('<I', data, 80)[0]
        if not count <= MAX_FACETS:
            raise ValueError('Model refused: the mesh has too many triangles.')
        points = [struct.unpack_from('<3f', data, 84 + i * 50 + 12 + j * 12) for i in range(count) for j in range(3)]
    else:
        points = [tuple(map(float, match)) for match in re.findall(b'\\bvertex\\s+([-+\\d.eE]+)\\s+([-+\\d.eE]+)\\s+([-+\\d.eE]+)', data)]
        if not len(points) <= MAX_FACETS * 3:
            raise ValueError('Model refused: the mesh has too many vertices.')
    return welded(points)

def transform(point, matrix):
    x, y, z = point
    return [x * matrix[0] + y * matrix[3] + z * matrix[6] + matrix[9], x * matrix[1] + y * matrix[4] + z * matrix[7] + matrix[10], x * matrix[2] + y * matrix[5] + z * matrix[8] + matrix[11]]

def inspect(data, filename, include_meshes=False):
    if not 0 < len(data) <= 32 * 1024 * 1024:
        raise ValueError('Modèle limité à 32 Mio.')
    parts = []
    if filename.lower().endswith('.stl'):
        vertices, faces = read_stl(data)
        parts.append({'part_id': 'part-001', 'name': filename, 'vertices': vertices, 'faces': faces})
    else:
        if not filename.lower().endswith('.3mf'):
            raise ValueError('Utiliser STL ou 3MF assemblé non tranché.')
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            items = package.infolist()
            if not (len(items) <= 1000 and sum((item.file_size for item in items)) <= 128 * 1024 * 1024):
                raise ValueError('Model refused: the 3MF archive is too large or holds too many entries.')
            if not not any((item.filename.lower().endswith('.gcode') for item in items)):
                raise ValueError('Le modèle est déjà tranché.')
            documents = {}

            def load(name):
                name = name.lstrip('/')
                path = PurePosixPath(name)
                if not (not path.is_absolute() and '..' not in path.parts and ('\\' not in name)):
                    raise ValueError('Model refused: the 3MF archive holds an unsafe path.')
                if not (name.startswith('3D/') and name.endswith('.model')):
                    raise ValueError('Model refused: the 3MF archive refers to a model outside 3D/.')
                if name not in documents:
                    raw = package.read(name)
                    if not (len(raw) <= 32 * 1024 * 1024 and b'<!DOCTYPE' not in raw.upper() and (b'<!ENTITY' not in raw.upper())):
                        raise ValueError('Model refused: a 3MF model part is too large or uses forbidden XML declarations.')
                    model = ET.fromstring(raw)
                    if not model.get('unit', 'millimeter') == 'millimeter':
                        raise ValueError('Exporter la CAO en millimètres.')
                    resources = model.find('{' + CORE + '}resources')
                    documents[name] = (model, {item.get('id'): item for item in resources.findall('{' + CORE + '}object')})
                return documents[name]

            def walk(document, identifier, stack, seen):
                if not (len(seen) < 20 and (document, identifier) not in seen):
                    raise ValueError('Assemblage cyclique ou trop profond.')
                model, objects = load(document)
                item = objects[identifier]
                mesh = item.find('{' + CORE + '}mesh')
                if mesh is not None:
                    if not (len(mesh.find('{' + CORE + '}vertices')) <= MAX_FACETS * 3 and len(mesh.find('{' + CORE + '}triangles')) <= MAX_FACETS):
                        raise ValueError('Model refused: a 3MF object has too many triangles.')
                    vertices = [tuple((float(vertex.get(axis)) for axis in ('x', 'y', 'z'))) for vertex in mesh.find('{' + CORE + '}vertices')]
                    faces = [tuple((int(face.get(axis)) for axis in ('v1', 'v2', 'v3'))) for face in mesh.find('{' + CORE + '}triangles')]
                    for matrix in stack:
                        vertices = [transform(vertex, matrix) for vertex in vertices]
                    vertices, faces = welded(vertices, faces)
                    parts.append({'part_id': 'part-' + str(len(parts) + 1).zfill(3), 'name': item.get('name', 'Partie ' + identifier)[:160], 'vertices': vertices, 'faces': faces})
                    if not len(parts) <= 64:
                        raise ValueError('Model refused: the model has more than 64 parts.')
                else:
                    components = item.find('{' + CORE + '}components')
                    if not components is not None:
                        raise ValueError('Model refused: a 3MF object has neither a mesh nor components.')
                    for component in components:
                        matrix = [float(value) for value in component.get('transform', ' '.join(map(str, IDENTITY))).split()]
                        if not len(matrix) == 12:
                            raise ValueError('Model refused: a 3MF transform is malformed.')
                        linked = next((value.lstrip('/') for key, value in component.attrib.items() if key.endswith('}path')), document)
                        walk(linked, component.get('objectid'), [matrix] + stack, seen + [(document, identifier)])
            model, _ = load('3D/3dmodel.model')
            build = model.find('{' + CORE + '}build')
            if not (build is not None and len(build) == 1):
                raise ValueError('Model refused: the 3MF build must hold one object; put several parts as components of that object.')
            item = build[0]
            matrix = [float(value) for value in item.get('transform', ' '.join(map(str, IDENTITY))).split()]
            if not len(matrix) == 12:
                raise ValueError('Model refused: a 3MF transform is malformed.')
            walk('3D/3dmodel.model', item.get('objectid'), [matrix], [])
    if not sum((len(part['faces']) for part in parts)) <= MAX_FACETS:
        raise ValueError('Model refused: the model has too many triangles in total.')
    for part in parts:
        part.update(mesh_stats(part['vertices'], part['faces']))
    low = [min((part['bounds_min_mm'][i] for part in parts)) for i in range(3)]
    high = [max((part['bounds_max_mm'][i] for part in parts)) for i in range(3)]
    dimensions = [round(high[i] - low[i], 4) for i in range(3)]
    if not all((0 < value <= 250 for value in dimensions)):
        raise ValueError('Pièce trop grande pour le processus borné.')
    result = {'filename': filename, 'sha256': hashlib.sha256(data).hexdigest(), 'dimensions_mm': dimensions, 'bounds_min_mm': low, 'bounds_max_mm': high, 'parts': parts, 'units': 'millimeter', 'single_assembly': True}
    if not include_meshes:
        result['parts'] = [{key: value for key, value in part.items() if key not in ('vertices', 'faces')} for part in parts]
    return result

def write_stl(path, vertices, faces):
    with path.open('wb') as stream:
        stream.write(b'Atelier verified material volume - millimetres'.ljust(80, b'\x00'))
        stream.write(struct.pack('<I', len(faces)))
        for face in faces:
            coordinates = tuple((value for index in face for value in vertices[index]))
            stream.write(struct.pack('<12fH', 0, 0, 0, *coordinates, 0))


def preview_mesh(data):
    """Geometry of any 3MF, sliced or not, for the library's 3D preview only.

    Unlike inspect(), it accepts several build items and sliced files, because it feeds
    a picture, never the slicer. Paths, XML declarations, sizes and depth stay bounded.
    """
    if not 0 < len(data) <= 64 * 1024 * 1024:
        raise ValueError('Preview limited to 64 MiB.')
    vertices, faces = [], []
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        items = package.infolist()
        if not (len(items) <= 2000 and sum(item.file_size for item in items) <= 256 * 1024 * 1024):
            raise ValueError('Preview refused: the 3MF archive is too large.')
        documents = {}

        def load(name):
            name = name.lstrip('/')
            path = PurePosixPath(name)
            if path.is_absolute() or '..' in path.parts or '\\' in name or not (name.startswith('3D/') and name.endswith('.model')):
                raise ValueError('Preview refused: unsafe 3MF path.')
            if name not in documents:
                raw = package.read(name)
                if len(raw) > 64 * 1024 * 1024 or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
                    raise ValueError('Preview refused: a 3MF model part is too large or uses forbidden XML declarations.')
                model = ET.fromstring(raw)
                resources = model.find('{' + CORE + '}resources')
                objects = {item.get('id'): item for item in resources.findall('{' + CORE + '}object')} if resources is not None else {}
                documents[name] = (model, objects)
            return documents[name]

        def matrix_of(element):
            matrix = [float(value) for value in element.get('transform', ' '.join(map(str, IDENTITY))).split()]
            if len(matrix) != 12:
                raise ValueError('Preview refused: malformed 3MF transform.')
            return matrix

        def walk(document, identifier, stack, depth):
            if depth > 20:
                raise ValueError('Preview refused: assembly too deep.')
            item = load(document)[1].get(identifier)
            if item is None:
                return
            mesh = item.find('{' + CORE + '}mesh')
            if mesh is not None:
                points = [tuple(float(vertex.get(axis)) for axis in ('x', 'y', 'z')) for vertex in mesh.find('{' + CORE + '}vertices')]
                for matrix in stack:
                    points = [transform(point, matrix) for point in points]
                offset = len(vertices)
                vertices.extend(points)
                for face in mesh.find('{' + CORE + '}triangles'):
                    faces.append(tuple(offset + int(face.get(axis)) for axis in ('v1', 'v2', 'v3')))
                if len(faces) > MAX_FACETS:
                    raise ValueError('Preview refused: too many triangles.')
                return
            components = item.find('{' + CORE + '}components')
            for component in (components if components is not None else []):
                linked = next((value.lstrip('/') for key, value in component.attrib.items() if key.endswith('}path')), document)
                walk(linked, component.get('objectid'), [matrix_of(component)] + stack, depth + 1)

        model, _ = load('3D/3dmodel.model')
        build = model.find('{' + CORE + '}build')
        for item in (build if build is not None else []):
            walk('3D/3dmodel.model', item.get('objectid'), [matrix_of(item)], 0)
    if not faces:
        raise ValueError('No geometry to preview in this 3MF.')
    return vertices, faces


def stl_bytes(vertices, faces):
    """Binary STL of a mesh, in memory."""
    out = [b'Vitrous preview'.ljust(80, b'\x00'), struct.pack('<I', len(faces))]
    for face in faces:
        out.append(struct.pack('<12fH', 0, 0, 0, *(value for index in face for value in vertices[index]), 0))
    return b''.join(out)
