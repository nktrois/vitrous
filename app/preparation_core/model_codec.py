"""Bounded STL/core-3MF reader for approved library models. Never executes project code."""
from array import array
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
MAX_TOTAL_FACETS = 1000000
MAX_MODEL_XML = 128 * 1024 * 1024
MAX_MODEL_ARCHIVE = 256 * 1024 * 1024

def mesh_stats(vertices, faces):
    if not (vertices and faces and (len(faces) <= MAX_FACETS)):
        raise ValueError('Maillage vide ou trop complexe.')
    edges = array('Q')
    count = len(vertices)
    volume = 0.0
    for a, b, c in faces:
        if not (len({a, b, c}) == 3 and all((0 <= index < len(vertices) for index in (a, b, c)))):
            raise ValueError('Model refused: a triangle refers to missing or repeated vertices.')
        for x, y in ((a, b), (b, c), (c, a)):
            edges.append(x * count + y if x < y else y * count + x)
        p, q, r = (vertices[index] for index in (a, b, c))
        if not all((math.isfinite(value) and abs(value) < 100000 for point in (p, q, r) for value in point)):
            raise ValueError('Model refused: a vertex has an invalid or huge coordinate.')
        volume += (p[0] * (q[1] * r[2] - q[2] * r[1]) + p[1] * (q[2] * r[0] - q[0] * r[2]) + p[2] * (q[0] * r[1] - q[1] * r[0])) / 6
    # Closed mesh: once sorted, edges come in pairs, and never in fours.
    edges = sorted(edges)
    if len(edges) % 2 or any(edges[i] != edges[i + 1] or i + 2 < len(edges) and edges[i + 1] == edges[i + 2] for i in range(0, len(edges), 2)):
        raise ValueError('Maillage non fermé : corriger la CAO avant de trancher.')
    if not volume > 0:
        raise ValueError('Volume orienté nul ou inversé.')
    low = [min((vertex[axis] for vertex in vertices)) for axis in range(3)]
    high = [max((vertex[axis] for vertex in vertices)) for axis in range(3)]
    return {'triangles': len(faces), 'volume_mm3': round(volume, 4), 'bounds_min_mm': low, 'bounds_max_mm': high}

def welded(points, faces=None):
    unique = []
    index = {}
    mapping = array('I')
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
        if any(not 0 <= corner < len(mapping) for face in faces for corner in face):
            raise ValueError('Model refused: a triangle refers to missing or repeated vertices.')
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
        points = (struct.unpack_from('<3f', data, 84 + i * 50 + 12 + j * 12) for i in range(count) for j in range(3))
    else:
        def ascii_points():
            for number, match in enumerate(re.finditer(b'\\bvertex\\s+([-+\\d.eE]+)\\s+([-+\\d.eE]+)\\s+([-+\\d.eE]+)', data)):
                if number >= MAX_FACETS * 3:
                    raise ValueError('Model refused: the mesh has too many vertices.')
                yield tuple(map(float, match.groups()))
        points = ascii_points()
    return welded(points)

def transform(point, matrix):
    x, y, z = point
    return [x * matrix[0] + y * matrix[3] + z * matrix[6] + matrix[9], x * matrix[1] + y * matrix[4] + z * matrix[7] + matrix[10], x * matrix[2] + y * matrix[5] + z * matrix[8] + matrix[11]]

def matrix_of(text):
    matrix = [float(value) for value in text.split()] if text else IDENTITY
    if len(matrix) != 12:
        raise ValueError('Model refused: a 3MF transform is malformed.')
    return matrix


def read_document(package, name, budget):
    """Stream one 3MF model part into compact arrays; its XML tree is never held in memory."""
    entry = package.getinfo(name)
    if entry.file_size > MAX_MODEL_XML:
        raise ValueError('Model refused: a 3MF model part is too large or uses forbidden XML declarations.')
    parser = ET.XMLPullParser(events=('start', 'end'))
    names = {'{' + CORE + '}' + tag: tag for tag in ('model', 'resources', 'object', 'mesh', 'vertices', 'vertex', 'triangles', 'triangle', 'components', 'component', 'build', 'item')}
    objects, build, path, stack, current = {}, [], [], [], None

    def number(element, axis, kind):
        try:
            return kind(element.get(axis))
        except (TypeError, ValueError):
            raise ValueError('Model refused: a 3MF mesh is malformed.') from None

    def consume():
        nonlocal current
        for event, element in parser.read_events():
            if event == 'end':
                path.pop()
                stack.pop()
                # Drop what has been read, or every vertex would stay attached to its parent.
                if stack:
                    del stack[-1][:]
                continue
            path.append(names.get(element.tag, '?'))
            stack.append(element)
            if len(path) > 64:
                raise ValueError('Model refused: a 3MF model part is nested too deeply.')
            where = tuple(path)
            if len(where) == 1 and element.get('unit', 'millimeter') != 'millimeter':
                raise ValueError('Exporter la CAO en millimètres.')
            if where == ('model', 'resources', 'object'):
                current = {'name': element.get('name'), 'mesh': None, 'components': None}
                objects[element.get('id')] = current
            elif where == ('model', 'resources', 'object', 'mesh'):
                if current['mesh'] is not None:
                    raise ValueError('Model refused: a 3MF mesh is malformed.')
                current['mesh'] = (array('d'), array('i'))
            elif where == ('model', 'resources', 'object', 'mesh', 'vertices', 'vertex'):
                current['mesh'][0].extend(number(element, axis, float) for axis in ('x', 'y', 'z'))
                budget['vertices'] += 1
                if len(current['mesh'][0]) > MAX_FACETS * 9 or budget['vertices'] > MAX_TOTAL_FACETS * 3:
                    raise ValueError('Model refused: a 3MF object has too many triangles.')
            elif where == ('model', 'resources', 'object', 'mesh', 'triangles', 'triangle'):
                corners = [number(element, axis, int) for axis in ('v1', 'v2', 'v3')]
                if not all(0 <= corner <= MAX_FACETS * 3 for corner in corners):
                    raise ValueError('Model refused: a triangle refers to missing or repeated vertices.')
                current['mesh'][1].extend(corners)
                budget['faces'] += 1
                if len(current['mesh'][1]) > MAX_FACETS * 3 or budget['faces'] > MAX_TOTAL_FACETS:
                    raise ValueError('Model refused: a 3MF object has too many triangles.')
            elif where == ('model', 'resources', 'object', 'components'):
                current['components'] = []
            elif where == ('model', 'resources', 'object', 'components', 'component'):
                linked = next((value.lstrip('/') for key, value in element.attrib.items() if key.endswith('}path')), name)
                current['components'].append((linked, element.get('objectid'), matrix_of(element.get('transform'))))
            elif where == ('model', 'build', 'item'):
                build.append((element.get('objectid'), matrix_of(element.get('transform'))))

    tail = b''
    with package.open(entry) as stream:
        while chunk := stream.read(65536):
            window = (tail + chunk).upper()
            # NUL bytes mean UTF-16 or UTF-32, where the declarations below would go unseen.
            if b'<!DOCTYPE' in window or b'<!ENTITY' in window or b'\0' in chunk:
                raise ValueError('Model refused: a 3MF model part is too large or uses forbidden XML declarations.')
            tail = chunk[-16:]
            parser.feed(chunk)
            consume()
    parser.close()
    consume()
    return objects, build


def model_loader(package):
    documents, budget = {}, {'vertices': 0, 'faces': 0}

    def load(name):
        name = name.lstrip('/')
        path = PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or '\\' in name:
            raise ValueError('Model refused: the 3MF archive holds an unsafe path.')
        if not (name.startswith('3D/') and name.endswith('.model')):
            raise ValueError('Model refused: the 3MF archive refers to a model outside 3D/.')
        if name not in documents:
            try:
                documents[name] = read_document(package, name, budget)
            except KeyError:
                raise ValueError('Model refused: a 3MF model part is missing.') from None
            except ET.ParseError:
                raise ValueError('Model refused: a 3MF model part is not valid XML.') from None
        return documents[name]
    return load


def placed(mesh, stack):
    """Vertices of a stored mesh, one at a time, after the transforms of its assembly."""
    values = mesh[0]
    for start in range(0, len(values), 3):
        point = values[start:start + 3]
        for matrix in stack:
            point = transform(point, matrix)
        yield tuple(point)


def triangles(mesh, offset=0):
    values = mesh[1]
    return [(values[i] + offset, values[i + 1] + offset, values[i + 2] + offset) for i in range(0, len(values), 3)]


def inspect(data, filename, include_meshes=False):
    if not 0 < len(data) <= 32 * 1024 * 1024:
        raise ValueError('Modèle limité à 32 Mio.')
    parts, total = [], 0

    def add(name, vertices, faces):
        nonlocal total
        total += len(faces)
        if total > MAX_TOTAL_FACETS:
            raise ValueError('Model refused: the model has too many triangles in total.')
        part = {'part_id': 'part-' + str(len(parts) + 1).zfill(3), 'name': name}
        if include_meshes:
            part.update(vertices=vertices, faces=faces)
        part.update(mesh_stats(vertices, faces))
        parts.append(part)
        if len(parts) > 64:
            raise ValueError('Model refused: the model has more than 64 parts.')

    if filename.lower().endswith('.stl'):
        add(filename, *read_stl(data))
    else:
        if not filename.lower().endswith('.3mf'):
            raise ValueError('Utiliser STL ou 3MF assemblé non tranché.')
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            items = package.infolist()
            if len(items) > 1000 or sum(item.file_size for item in items) > MAX_MODEL_ARCHIVE:
                raise ValueError('Model refused: the 3MF archive is too large or holds too many entries.')
            if any(item.filename.lower().endswith('.gcode') for item in items):
                raise ValueError('Le modèle est déjà tranché.')
            load = model_loader(package)

            def walk(document, identifier, stack, seen):
                if len(seen) >= 20 or (document, identifier) in seen:
                    raise ValueError('Assemblage cyclique ou trop profond.')
                item = load(document)[0].get(identifier)
                if item is None:
                    raise ValueError('Model refused: a 3MF component refers to a missing object.')
                if item['mesh'] is not None:
                    name = 'Partie ' + identifier if item['name'] is None else item['name']
                    add(name[:160], *welded(placed(item['mesh'], stack), triangles(item['mesh'])))
                elif item['components'] is None:
                    raise ValueError('Model refused: a 3MF object has neither a mesh nor components.')
                else:
                    for linked, child, matrix in item['components']:
                        walk(linked, child, [matrix] + stack, seen + [(document, identifier)])

            build = load('3D/3dmodel.model')[1]
            if len(build) != 1:
                raise ValueError('Model refused: the 3MF build must hold one object; put several parts as components of that object.')
            walk('3D/3dmodel.model', build[0][0], [build[0][1]], [])
    low = [min((part['bounds_min_mm'][i] for part in parts)) for i in range(3)]
    high = [max((part['bounds_max_mm'][i] for part in parts)) for i in range(3)]
    dimensions = [round(high[i] - low[i], 4) for i in range(3)]
    if not all((0 < value <= 250 for value in dimensions)):
        raise ValueError('Model refused: it measures ' + ' x '.join(f'{value:g}' for value in dimensions) + ' mm; each side must be above 0 and at most 250 mm.')
    return {'filename': filename, 'sha256': hashlib.sha256(data).hexdigest(), 'dimensions_mm': dimensions, 'bounds_min_mm': low, 'bounds_max_mm': high, 'parts': parts, 'units': 'millimeter', 'single_assembly': True}

def write_stl(path, vertices, faces):
    with path.open('wb') as stream:
        stream.write(b'Atelier verified material volume - millimetres'.ljust(80, b'\x00'))
        stream.write(struct.pack('<I', len(faces)))
        for face in faces:
            coordinates = tuple((value for index in face for value in vertices[index]))
            stream.write(struct.pack('<12fH', 0, 0, 0, *coordinates, 0))


def preview_mesh(source):
    """Geometry of any 3MF, sliced or not, for the library's 3D preview only.

    Unlike inspect(), it accepts several build items and sliced files, because it feeds
    a picture, never the slicer. Takes a path or bytes; the G-code inside is not read.
    """
    vertices, faces = [], []
    with zipfile.ZipFile(io.BytesIO(source) if isinstance(source, bytes) else source) as package:
        if len(package.infolist()) > 2000:
            raise ValueError('Preview refused: the 3MF archive holds too many entries.')
        load = model_loader(package)

        def walk(document, identifier, stack, depth):
            if depth > 20:
                raise ValueError('Preview refused: assembly too deep.')
            item = load(document)[0].get(identifier)
            if item is None:
                return
            if item['mesh'] is not None:
                if len(faces) + len(item['mesh'][1]) // 3 > MAX_FACETS:
                    raise ValueError('Preview refused: too many triangles.')
                offset = len(vertices)
                vertices.extend(placed(item['mesh'], stack))
                faces.extend(triangles(item['mesh'], offset))
                if any(corner >= len(vertices) for face in faces[-(len(item['mesh'][1]) // 3 or 1):] for corner in face):
                    raise ValueError('Preview refused: a triangle refers to a missing vertex.')
                return
            for linked, child, matrix in item['components'] or []:
                walk(linked, child, [matrix] + stack, depth + 1)

        for identifier, matrix in load('3D/3dmodel.model')[1]:
            walk('3D/3dmodel.model', identifier, [matrix], 0)
    if not faces:
        raise ValueError('No geometry to preview in this 3MF.')
    return vertices, faces


def stl_bytes(vertices, faces):
    """Binary STL of a mesh, in memory."""
    out = [b'Vitrous preview'.ljust(80, b'\x00'), struct.pack('<I', len(faces))]
    for face in faces:
        out.append(struct.pack('<12fH', 0, 0, 0, *(value for index in face for value in vertices[index]), 0))
    return b''.join(out)
