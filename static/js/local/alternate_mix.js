// Alternate mix, in the browser: app/actions/alternate_mix.py.
const LocalAlternateMix = {
  async run( qpdf , source , work , options , hooks , sourceName ) {
    hooks.progress( 0 , "" );
    const [ first , second ] = hooks.sources;
    const pageCount = LocalSplit.pageCount( qpdf , first.path ) + LocalSplit.pageCount( qpdf , second.path );
    const target = work + "/mixed.pdf";
    await LocalCut.join( qpdf , [ [ first.path , "1-z" ] , [ second.path , options.reverse ? "z-1" : "1-z" ] ] , target , { collate: true } );
    const name = LocalPages.stem( sourceName ) + " - mixed.pdf";
    await hooks.output( name , target , { pages: pageCount , first_page: 1 , last_page: pageCount , title: "" } );
    hooks.progress( 1 , name );
    return { pages: pageCount };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalAlternateMix };
