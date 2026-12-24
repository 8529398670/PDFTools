// Taking chosen pages out of a PDF, in the browser: app/actions/cut.py, with
// the same qpdf page selection and, after it, the links to pages left behind
// removed (LocalSplit.finish, given a section with no bookmarks of its own).
const LocalCut = {
  // chosen: pages from 0, in order. keepDocument keeps the title, bookmarks
  // and attachments too.
  async cut( qpdf , source , chosen , target , keepDocument ) {
    const pages = LocalPages;
    const pagesOnly = target.replace( /\.pdf$/ , ".pages.pdf" );
    const start = keepDocument ? [ source , "--pages" , "." ] : [ "--empty" , "--pages" , source ];
    await qpdf.prepare( pagesOnly );
    try {
      qpdf.ok( start.concat( [ pages.ranges( chosen ) , "--" , pagesOnly ] ) );
      await qpdf.prepare( target );
      LocalSplit.finish( qpdf , { mark: null } , pagesOnly , target );
    } finally {
      qpdf.remove( pagesOnly );
    }
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalCut };
