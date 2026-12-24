// Extract pages, in the browser: app/actions/extract_pages.py.
const LocalExtractPages = {
  async run( qpdf , source , work , options , hooks , sourceName ) {
    hooks.progress( 0 , "" );
    const chosen = LocalPages.parseChosen( options.pages , LocalSplit.pageCount( qpdf , source ) );
    const target = work + "/" + ( hooks.prefix || "" ) + "extracted.pdf";
    await LocalCut.cut( qpdf , source , chosen , target );
    const name = LocalPages.stem( sourceName ) + " - extracted.pdf";
    await hooks.output( name , target , { pages: chosen.length , first_page: chosen[ 0 ] + 1 , last_page: chosen[ chosen.length - 1 ] + 1 , title: "" } );
    hooks.progress( 1 , name );
    return { pages: chosen.length };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalExtractPages };
