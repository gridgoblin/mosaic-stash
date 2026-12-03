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
