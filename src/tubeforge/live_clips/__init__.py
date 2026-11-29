"""Live clipping: a dedicated recorder process keeps a bounded rolling buffer of a live stream; moments are saved from it
and sent through the normal clip pipeline. Nothing here approves or publishes anything. The clip engine package
(``tubeforge/clips``) never imports this package."""
