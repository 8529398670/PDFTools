// Delete pages, in the browser: app/actions/delete_pages.py.
const LocalDeletePages = {
  async run( qpdf , source , work , options , hooks , sourceName ) {
    hooks.progress( 0 , "" );
    const pageCount = LocalSplit.pageCount( qpdf , source );
    const removed = new Set( LocalPages.parseChosen( options.pages , pageCount ) );
    const kept = Array.from( { length: pageCount } , ( _ , index ) => index ).filter( ( page ) => !removed.has( page ) );
    if ( kept.length === 0 ) throw new Error( "no_pages_left" );
    const target = work + "/" + ( hooks.prefix || "" ) + "trimmed.pdf";
    await LocalCut.cut( qpdf , source , kept , target , true );
    const name = LocalPages.stem( sourceName ) + " - trimmed.pdf";
    await hooks.output( name , target , { pages: kept.length , first_page: 1 , last_page: kept.length , title: "" } );
    hooks.progress( 1 , name );
    return { pages: kept.length , removed: removed.size };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalDeletePages };
