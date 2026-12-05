"""The GraphQL documents."""

PERFORMERS = """
query Performers {
  findPerformers(filter: {per_page: -1, sort: "name", direction: ASC}) {
    performers { id name }
  }
}"""

TAGS = """
query Tags {
  findTags(filter: {per_page: -1, sort: "name", direction: ASC}) {
    tags { id name }
  }
}"""

SCENES = """
query Scenes($scene_filter: SceneFilterType, $filter: FindFilterType) {
  findScenes(scene_filter: $scene_filter, filter: $filter) {
    count
    scenes {
      id title date
      files { path duration }
      performers { id name }
      tags { id name }
    }
  }
}"""

SCENE_FIELDS = """
  id title date details rating100 o_counter play_count
  studio { name }
  performers { id name }
  tags { id name }
  files { path size width height duration video_codec audio_codec frame_rate bit_rate fingerprints { type value } }
  scene_markers { id seconds end_seconds title primary_tag { name } tags { name } }
  paths { screenshot }
"""

SCENE_BY_HASH = """
query SceneByHash($oshash: String) {
  findSceneByHash(input: {oshash: $oshash}) {""" + SCENE_FIELDS + """}
}"""

SCENE_BY_PATH = """
query SceneByPath($path: String!) {
  findScenes(scene_filter: {path: {value: $path, modifier: EQUALS}}, filter: {per_page: 1}) {
    scenes {""" + SCENE_FIELDS + """}
  }
}"""

SET_RATING = """
mutation SetRating($id: ID!, $rating100: Int) {
  sceneUpdate(input: {id: $id, rating100: $rating100}) { id rating100 }
}"""

SCENE_BY_ID = """
query SceneById($id: ID!) {
  findScene(id: $id) {""" + SCENE_FIELDS + """}
}"""

CREATE_TAG = """
mutation CreateTag($name: String!) {
  tagCreate(input: {name: $name}) { id name }
}"""

CREATE_MARKER = """
mutation CreateMarker($scene_id: ID!, $seconds: Float!, $end_seconds: Float, $primary_tag_id: ID!, $tag_ids: [ID!]) {
  sceneMarkerCreate(input: {scene_id: $scene_id, title: "", seconds: $seconds, end_seconds: $end_seconds,
                            primary_tag_id: $primary_tag_id, tag_ids: $tag_ids}) { id }
}"""

UPDATE_MARKER = """
mutation UpdateMarker($id: ID!, $seconds: Float, $end_seconds: Float, $primary_tag_id: ID, $tag_ids: [ID!]) {
  sceneMarkerUpdate(input: {id: $id, seconds: $seconds, end_seconds: $end_seconds,
                            primary_tag_id: $primary_tag_id, tag_ids: $tag_ids}) { id }
}"""

DELETE_MARKER = """
mutation DeleteMarker($id: ID!) {
  sceneMarkerDestroy(id: $id)
}"""

SCENES_WITH_MARKERS = """
query ScenesWithMarkers {
  findScenes(scene_filter: {has_markers: "true"}, filter: {per_page: -1}) {
    scenes {""" + SCENE_FIELDS + """}
  }
}"""
