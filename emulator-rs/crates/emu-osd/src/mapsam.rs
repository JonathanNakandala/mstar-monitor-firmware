//! The embedded Samsung G5 maps, one per build: the addresses move with the application.

use crate::map::OsdMap;

const B1005: &str = include_str!("../../../data/osd/samsung-odyssey-g5-1005.3.json");
const B1012: &str = include_str!("../../../data/osd/samsung-odyssey-g5-1012.1.json");

impl OsdMap {
    /// The map of a Samsung G5 build (`1005.3` or `1012.1`, the board profile's build ids).
    #[must_use]
    pub fn embedded_samsung(build: &str) -> Option<Self> {
        let text = match build {
            "1005.3" => B1005,
            "1012.1" => B1012,
            _ => return None,
        };
        Self::parse(text).ok()
    }
}

#[cfg(test)]
mod tests {
    use crate::map::OsdMap;
    use crate::res::Containers;

    #[test]
    fn both_builds_have_a_map_with_planes_and_the_released_containers() {
        for build in ["1005.3", "1012.1"] {
            let m = OsdMap::embedded_samsung(build).unwrap();
            assert_eq!((m.board.as_str(), m.partitions), ("samsung-odyssey-g5", Containers::SAMSUNG));
            assert!(m.present.is_some() && m.fill.is_some() && m.pos_current.is_some() && m.plane == Some((800, 600)));
        }
        assert!(OsdMap::embedded_samsung("1000.0").is_none());
    }
}
