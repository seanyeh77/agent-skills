import { definePreparserSetup } from '@slidev/types'

// Definition and quiz slides have no # heading: their term or question becomes the slide title,
// so the slide can be found with g (go to slide) and in the overview.
export default definePreparserSetup(() => [{
  async transformSlide(_content, frontmatter) {
    if (!frontmatter.title && (frontmatter.term || frontmatter.question))
      frontmatter.title = frontmatter.term || frontmatter.question
    return undefined
  },
}])
