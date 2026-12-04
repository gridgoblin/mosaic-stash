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
  files { path size width height duration video_codec audio_codec frame_rate bit_rate }
  scene_markers { seconds end_seconds title primary_tag { name } }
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
