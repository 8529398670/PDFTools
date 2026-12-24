// Merge, in the browser: app/actions/merge.py. The sources are hooks.sources
// ([ { path , name } ]), as for every tool that joins files.
const LocalMerge = {
  DEFAULTS: { bookmarks: true },

  firstPage( mark ) {
    if ( mark.page !== null ) return mark.page;
    for ( const child of mark.children ) {
      const page = this.firstPage( child );
      if ( page !== null ) return page;
    }
    return null;
  },

  items( marks , offset ) {
    return marks.map( ( mark ) => ( { title: mark.title , page: this.firstPage( mark ) , children: mark.children } ) )
      .filter( ( mark ) => mark.page !== null )
      .map( ( mark ) => ( { title: mark.title , page: mark.page + offset , children: this.items( mark.children , offset ) } ) );
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const tree = [];
    let pageCount = 0;
    for ( const one of hooks.sources ) {
      const count = LocalSplit.pageCount( qpdf , one.path );
      if ( options.bookmarks && count ) {
        tree.push( { title: LocalPages.stem( one.name ) , page: pageCount , children: this.items( LocalSplit.marks( qpdf , one.path , count ) , pageCount ) } );
      }
      pageCount += count;
    }
    hooks.progress( 0.1 , "" );
    const target = work + "/merged.pdf";
    await LocalCut.join( qpdf , hooks.sources.map( ( one ) => [ one.path , "1-z" ] ) , target , { tree } );
    const name = LocalPages.stem( sourceName ) + " - merged.pdf";
    await hooks.output( name , target , { pages: pageCount , first_page: 1 , last_page: pageCount , title: "" } );
    hooks.progress( 1 , name );
    return { files: hooks.sources.length , pages: pageCount };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalMerge };
